"""
Audio processing and FFT computation for FFT visualizer.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collections import deque
import math
import numpy as np  # type: ignore
from dataclasses import dataclass, replace
import threading
import time
from typing import Any, Optional
import sounddevice as sd  # type: ignore

from config.settings import AudioSettings, FrequencySettings, SensitivitySettings
from core.analysis_plan import (
    AGGREGATION_BAND_ENERGY,
    AGGREGATION_MEAN,
    FREQUENCY_SCALE_DEFAULT,
    StandardAnalysisCandidate,
    StandardAnalysisPlan,
    compile_standard_analysis_plan,
)
from core.beat_tracker import WINDOW as BEAT_WINDOW, BeatTracker
from core.frequency_windows import LONGEST_WINDOW, WINDOW_SIZES, FrequencyWindows
from core.layer_analysis import LayerAnalysis, LayerAnalysisRunner, SharedSpectra
from core.level_meter import LevelMeter, level_bars
from core.music_signals import SIGNAL_COUNT, MusicSignalsDetector
from core.sound_parts import SoundParts


# What a capture dtype's samples are multiplied by to reach float32 in [-1, 1].
# float32 arrives scaled; int32 is the Bluetooth loopback's S32LE (see
# core/audio_source.py), scaled by 2**-31 as PortAudio's own conversion does.
_CAPTURE_SCALES = {"float32": None, "int32": 1.0 / 2_147_483_648}

# What the room's noise is measured over (ADR-0030): about six bands to an octave.
ROOM_HZ = (20.0, 20_000.0)
ROOM_BANDS = 60


def _capture_scale(capture_dtype: str) -> Optional[float]:
    """Return the int-to-float scale for a capture dtype, or None for float32."""
    try:
        return _CAPTURE_SCALES[capture_dtype]
    except KeyError:
        raise ValueError(f"unsupported capture dtype: {capture_dtype!r}") from None


@dataclass
class FFTData:
    """Processed FFT data passed to visualizers."""
    bars: np.ndarray              # Raw bar values after noise floor
    smoothed_bars: np.ndarray     # After smoothing applied
    normalized_bars: np.ndarray   # Normalized 0-1 (or >1 for overflow)
    peak_heights: np.ndarray      # Peak indicator positions (0-1)
    raw_magnitudes: np.ndarray    # Raw FFT magnitudes
    current_scale: float          # Current normalization scale
    sample_rate: int              # Audio sample rate
    num_bins: int                 # Number of frequency bins


class _LatestAnalysisTransport:
    """Fixed two-slot, latest-value transport for one analysis result."""

    def __init__(self, num_bins: int, dtype: type = np.float32) -> None:
        self.slots = (
            np.zeros(num_bins, dtype=dtype),
            np.zeros(num_bins, dtype=dtype),
        )
        self._lock = threading.Lock()
        self._active_epoch = 0
        self._writing_index: Optional[int] = None
        self._published_index: Optional[int] = None
        self._published_epoch = 0
        self._leased_index: Optional[int] = None
        self._slot_sequences = [0, 0]
        self._slot_published_time_ns = [0, 0]
        self.published_sequence = 0
        self.published_time_ns = 0
        self.transport_drop_count = 0
        self.last_acquired_sequence = 0
        self.last_acquired_time_ns = 0

    def activate_epoch(self, epoch: int) -> None:
        """Reject future publications from every earlier worker state."""
        with self._lock:
            self._active_epoch = epoch

    def claim_write(self) -> Optional[np.ndarray]:
        """Claim one safe inactive slot without waiting or allocating."""
        with self._lock:
            if self._writing_index is not None:
                raise RuntimeError("analysis transport already has a claimed write slot")
            for index, slot in enumerate(self.slots):
                if index not in (self._published_index, self._leased_index):
                    self._writing_index = index
                    return slot
            self.transport_drop_count += 1
            return None

    def publish_claimed(self, epoch: int) -> bool:
        """Publish the completely filled slot if its worker epoch is still active."""
        with self._lock:
            index = self._writing_index
            if index is None:
                raise RuntimeError("analysis transport has no claimed write slot")
            self._writing_index = None
            if epoch != self._active_epoch:
                self.transport_drop_count += 1
                return False
            self.published_sequence += 1
            self._published_index = index
            self._published_epoch = epoch
            self.published_time_ns = time.monotonic_ns()
            self._slot_sequences[index] = self.published_sequence
            self._slot_published_time_ns[index] = self.published_time_ns
            return True

    def abort_claimed(self) -> None:
        """Release a producer claim after analysis fails."""
        with self._lock:
            self._writing_index = None

    def acquire_latest(self, epoch: int) -> Optional[np.ndarray]:
        """Lease the newest complete slot while the caller owns the active epoch."""
        with self._lock:
            if self._leased_index is not None:
                raise RuntimeError("analysis transport slot is already leased")
            if (
                self._published_index is None
                or epoch != self._active_epoch
            ):
                return None
            self._leased_index = self._published_index
            self.last_acquired_sequence = self._slot_sequences[self._leased_index]
            self.last_acquired_time_ns = self._slot_published_time_ns[
                self._leased_index
            ]
            return self.slots[self._leased_index]

    @property
    def empty(self) -> bool:
        """Whether a reader would get nothing yet."""
        return self._published_index is None

    def forget_published(self) -> None:
        """Drop the published result so a later reader gets None until a new one.

        For music signals and the primary projection: after reactivation a reader must
        never see what was there before (a lease already held is unaffected).
        """
        with self._lock:
            self._published_index = None

    def release_latest(self) -> None:
        """Release the consumer lease after scaling finishes reading the slot."""
        with self._lock:
            if self._leased_index is None:
                raise RuntimeError("analysis transport has no leased slot")
            self._leased_index = None


@dataclass(slots=True)
class _ProjectionRecord:
    """Mutable control-plane owner for one fixed projection transport."""

    candidate: StandardAnalysisCandidate
    transport: _LatestAnalysisTransport
    # Lives as long as the projection, so its buffers keep identity (D-016).
    meter: LevelMeter
    plan: Optional[StandardAnalysisPlan] = None
    epoch: int = 0
    # The layer's own analysis, or None for the launch's. An idle projection (a hidden
    # layer's) is filled only while its level meter is read.
    analysis: Optional[LayerAnalysis] = None
    idle: bool = False


@dataclass(frozen=True, slots=True)
class _WorkerProjectionState:
    """One immutable projection snapshot consumed by the worker."""

    token: object
    plan: StandardAnalysisPlan  # carries the per-bar floor (fft-frequency-projection D-030)
    transport: _LatestAnalysisTransport
    epoch: int
    meter: Optional[LevelMeter] = None
    idle: bool = False

    @property
    def wanted(self) -> bool:
        return not self.idle or (self.meter is not None and self.meter.armed)


@dataclass(frozen=True, slots=True)
class _WorkerLayerAnalysis:
    """One analysis that layers chose for themselves, and its projections (ADR-0012)."""

    runner: LayerAnalysisRunner
    projections: tuple[_WorkerProjectionState, ...]
    parts: Optional[SoundParts] = None  # when it leaves only a part of the sound (ADR-0024)


@dataclass(frozen=True, slots=True)
class _WorkerSignalsState:
    """The active music-signals detector and its transport (music-automata D-012)."""

    detector: MusicSignalsDetector
    transport: _LatestAnalysisTransport
    epoch: int


@dataclass(frozen=True, slots=True)
class _WorkerAnalysisState:
    """One transform plus all projections for a sample generation."""

    fft_size: int
    window: np.ndarray
    projections: tuple[_WorkerProjectionState, ...]
    signals: Optional[_WorkerSignalsState] = None
    # Set for a window per frequency, which replaces the one-window transform.
    frequency_windows: Optional[FrequencyWindows] = None
    # Analyses of layers' own, shortest window first.
    layer_analyses: tuple[_WorkerLayerAnalysis, ...] = ()

    @property
    def plan(self) -> StandardAnalysisPlan:
        """Compatibility view of the primary projection plan."""
        return self.projections[0].plan

    @property
    def epoch(self) -> int:
        """Compatibility view of the primary projection epoch."""
        return self.projections[0].epoch


class AudioProjection:
    """A lightweight 64-bin view backed by one shared capture/FFT owner."""

    def __init__(self, owner: "AudioProcessor", token: object) -> None:
        self._owner = owner
        self._token = token

    def setup(self) -> int:
        return self._owner.sample_rate

    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None

    def get_fft_magnitudes(self) -> Optional[np.ndarray]:
        self._owner._raise_worker_failure()
        record = self._owner._projection_record(self._token)
        if record.plan is None:
            raise RuntimeError("Call setup() before get_fft_magnitudes()")
        return record.transport.acquire_latest(record.epoch)

    def release_fft_magnitudes(self) -> None:
        self._owner._projection_record(self._token).transport.release_latest()

    def read_levels(self) -> dict:
        """This projection's level window; see :meth:`AudioProcessor.read_levels`."""
        return self._owner._read_levels(self._token)

    @property
    def analysis_sequence(self) -> int:
        return self._owner._projection_record(
            self._token
        ).transport.published_sequence

    @property
    def transport_drop_count(self) -> int:
        return self._owner._projection_record(
            self._token
        ).transport.transport_drop_count

    @property
    def latest_analysis_publish_time_ns(self) -> int:
        return self._owner._projection_record(
            self._token
        ).transport.published_time_ns

    @property
    def last_acquired_analysis_sequence(self) -> int:
        return self._owner._projection_record(
            self._token
        ).transport.last_acquired_sequence

    @property
    def last_acquired_analysis_publish_time_ns(self) -> int:
        return self._owner._projection_record(
            self._token
        ).transport.last_acquired_time_ns


class AudioSignalsView:
    """The music-signals result of one shared capture/FFT owner (D-013, D-015).

    It has the same lease surface as a projection, so the layer plan leases it once
    per frame like any analyzer. The leased vector is in ``SIGNAL_LAYOUT`` order.
    """

    def __init__(self, owner: "AudioProcessor") -> None:
        self._owner = owner

    def setup(self) -> int:
        return self._owner.sample_rate

    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None

    def get_fft_magnitudes(self) -> Optional[np.ndarray]:
        owner = self._owner
        owner._raise_worker_failure()
        return owner._signals_transport.acquire_latest(owner._signals_epoch)

    def release_fft_magnitudes(self) -> None:
        self._owner._signals_transport.release_latest()

    @property
    def analysis_sequence(self) -> int:
        return self._owner._signals_transport.published_sequence

    @property
    def last_acquired_analysis_sequence(self) -> int:
        return self._owner._signals_transport.last_acquired_sequence

    @property
    def last_acquired_analysis_publish_time_ns(self) -> int:
        return self._owner._signals_transport.last_acquired_time_ns


class AudioProcessor:
    """
    Handles audio capture and FFT processing.
    
    Responsible for:
    - Audio input stream management
    - FFT computation
    - Frequency binning with logarithmic distribution
    - Noise floor subtraction (dBFS, before weighting) and full-scale normalization
    """
    
    def __init__(
        self,
        audio_settings: AudioSettings,
        freq_settings: FrequencySettings,
        sensitivity_settings: SensitivitySettings,
        num_bins: int
    ):
        """
        Initialize audio processor.
        
        Args:
            audio_settings: Audio device and buffer configuration
            freq_settings: Frequency range configuration
            sensitivity_settings: Noise floor and frequency weighting
            num_bins: Number of frequency bins (typically matrix width)
        """
        self.audio_settings = audio_settings
        self._capture_scale = _capture_scale(audio_settings.capture_dtype)
        self.freq_settings = freq_settings
        self.sensitivity_settings = sensitivity_settings
        self.num_bins = num_bins
        
        # Audio state
        self.latest_samples: Optional[np.ndarray] = None
        self.have_data: bool = False
        self.sample_rate: int = 0
        self.sample_generation: int = 0
        self.callback_status_count: int = 0
        self.last_analyzed_generation: int = 0
        self.skipped_generation_count: int = 0
        # Times the worker published bars, whichever analysis they came from.
        self.published_analyses: int = 0
        self.worker_failure_count: int = 0
        self._last_seen_generation: int = 0
        self._sample_lock = threading.Lock()
        self._analysis_wake = threading.Event()
        self._analysis_stop = threading.Event()
        self._analysis_thread: Optional[threading.Thread] = None
        self._worker_failure: Optional[BaseException] = None
        self._worker_state: Optional[_WorkerAnalysisState] = None
        
        # The standard projection is validated now and compiled after setup learns
        # the device sample rate.  The hot path reads only ``active_plan``.
        self.analysis_candidate = StandardAnalysisCandidate.from_settings(
            audio_settings,
            freq_settings,
            sensitivity_settings,
            num_bins,
        )
        self.active_plan: Optional[StandardAnalysisPlan] = None
        self._primary_projection_token = object()
        self._projection_records: dict[object, _ProjectionRecord] = {
            self._primary_projection_token: _ProjectionRecord(
                candidate=self.analysis_candidate,
                transport=_LatestAnalysisTransport(num_bins),
                meter=LevelMeter(num_bins),
            )
        }
        # Kept as a compatibility alias for focused diagnostics and telemetry.
        self._analysis_transport = self._projection_records[
            self._primary_projection_token
        ].transport

        # Music signals run only while a layer reads them (music-automata D-012).
        # The transport, its view, and the running event totals live as long as
        # the processor; each activation gets a fresh detector.
        self._signals_transport = _LatestAnalysisTransport(
            SIGNAL_COUNT, dtype=np.float64
        )
        self._signals_view = AudioSignalsView(self)
        self._signals_detector: Optional[MusicSignalsDetector] = None
        self._signals_active = False
        self._signals_epoch = 0

        # The last seconds of capture, kept only while something asked for them
        # (keep_recent), and the album-art layers' finder (core/song_finder.py).
        self._recent: Optional[deque[np.ndarray]] = None

        # A window longer than one callback block: the callback keeps references to the
        # newest blocks that fill the window, and the worker joins them in one fixed
        # buffer. None when a block is a window. A window is ready after every hop of
        # new samples. When a hop is several blocks, its references wait in
        # ``_ready_blocks`` while the next one fills.
        self._window_blocks: Optional[deque[np.ndarray]] = None
        self._window_buffer: Optional[np.ndarray] = None
        self._worker_blocks: list[np.ndarray] = []
        self._ready_blocks: Any = None
        self._ready_count = 0
        # The newest blocks, whatever the launch's window: references, for the layers'
        # own analyses, which so start from sound already heard. ``_block_count``
        # numbers the blocks. The worker joins them in ``_history_buffer``.
        self._block_count = 0
        self._history: deque[np.ndarray] = deque(
            maxlen=max(1, LONGEST_WINDOW // audio_settings.callback_size)
        )
        self._history_blocks: list[np.ndarray] = []
        self._history_buffer: Optional[np.ndarray] = None
        self._spectra: Optional[SharedSpectra] = None
        self._layer_runners: dict[LayerAnalysis, LayerAnalysisRunner] = {}
        self._frequency_windows: Optional[FrequencyWindows] = None
        # The beat, for the colors. It runs only while someone asks for it (ADR-0021).
        self.beats: Optional[BeatTracker] = None
        # What tells drums from held sounds, made at the first need (ADR-0024).
        self._parts: Optional[SoundParts] = None
        # The whole range's level, for measuring the room (ADR-0030); made at the first read.
        self._room: Optional[AudioProjection] = None
        self._parts_spectrum: Optional[np.ndarray] = None
        if (
            audio_settings.analysis_method == "per_frequency"
            and audio_settings.block_size != LONGEST_WINDOW
        ):
            raise ValueError(f"per_frequency needs a block_size of {LONGEST_WINDOW}")
        self._blocks_per_analysis = 1
        self._blocks_until_ready = 1
        if audio_settings.callback_size < audio_settings.block_size:
            if audio_settings.block_size % audio_settings.callback_size:
                raise ValueError("block_size must be a multiple of the callback size")
            if audio_settings.hop_size % audio_settings.callback_size:
                raise ValueError("the hop must be a multiple of the callback size")
            self._blocks_per_analysis = (
                audio_settings.hop_size // audio_settings.callback_size
            )
            self._window_buffer = np.zeros(audio_settings.block_size, dtype=np.float32)
        self._clear_window()
        self.song_finder: Any = None

        # Stream (initialized in start())
        self._stream: Optional[sd.InputStream] = None

    @staticmethod
    def _transform_key(candidate: StandardAnalysisCandidate) -> tuple[int, int]:
        """Identify FFT math independently from projection-only settings."""
        return (candidate.block_size, candidate.fft_size)

    def _projection_record(self, token: object) -> _ProjectionRecord:
        try:
            return self._projection_records[token]
        except KeyError as exc:
            raise RuntimeError("projection is no longer active") from exc

    def create_projection(
        self,
        candidate: StandardAnalysisCandidate,
        analysis: Optional[LayerAnalysis] = None,
        *,
        idle: bool = False,
    ) -> AudioProjection:
        """Create one projection without opening another capture stream.

        It reads the launch's analysis, or its layer's own ``analysis``. ``idle`` is
        for a hidden layer: it is filled only while its level meter is read.
        """
        fft_size = self.analysis_candidate.fft_size
        block_size = (
            self.analysis_candidate.block_size if analysis is None else analysis.block_size
        )
        if self._transform_key(candidate) != (block_size, fft_size):
            raise ValueError(
                "a projection must share its analysis's block_size and fft_size"
            )
        if analysis is not None and LONGEST_WINDOW % self.audio_settings.callback_size:
            raise ValueError(
                f"a layer's own analysis needs capture blocks that divide {LONGEST_WINDOW}"
            )
        token = object()
        record = _ProjectionRecord(
            candidate=candidate,
            # Beside a part of the sound go the whole sound's bars, for auto level.
            transport=_LatestAnalysisTransport(
                candidate.num_bins * (2 if analysis is not None and analysis.part else 1)
            ),
            meter=LevelMeter(candidate.num_bins),
            analysis=analysis,
            idle=idle,
        )
        self._projection_records[token] = record
        try:
            if self.sample_rate > 0:
                record.plan = self.compile_analysis_candidate(candidate)
                self._publish_worker_state({token})
        except BaseException:
            self._projection_records.pop(token, None)
            raise
        return AudioProjection(self, token)

    @property
    def primary_idle(self) -> bool:
        """Whether no visible layer reads the primary projection."""
        return self._projection_record(self._primary_projection_token).idle

    def set_primary_idle(self, idle: bool) -> None:
        """Fill the primary projection, or only while its level meter is read (control thread)."""
        record = self._projection_record(self._primary_projection_token)
        if bool(idle) == record.idle:
            return
        if not idle:
            record.transport.forget_published()  # it may be minutes old
        record.idle = bool(idle)
        if self.sample_rate > 0:
            self._publish_worker_state(set())

    def signals_view(self) -> AudioSignalsView:
        """The one music-signals view; it reads nothing until signals are active."""
        return self._signals_view

    @property
    def signals_active(self) -> bool:
        return self._signals_active

    def set_signals_active(self, active: bool) -> None:
        """Turn the music-signals detector on or off (control thread, D-012).

        Turning it on starts a fresh detector whose event totals continue from the
        last ones, so a count never moves backwards. Either change moves the
        signals epoch, so a result from the previous state is never published.
        """
        active = bool(active)
        if active == self._signals_active:
            return
        self._signals_active = active
        self._signals_epoch += 1
        self._signals_transport.activate_epoch(self._signals_epoch)
        self._signals_transport.forget_published()
        if active and self.sample_rate > 0:
            self._signals_detector = self._new_signals_detector()
        if self.sample_rate > 0:
            self._publish_worker_state(set())

    def _new_signals_detector(self) -> MusicSignalsDetector:
        previous = self._signals_detector
        plan = self._projection_record(self._primary_projection_token).plan
        if plan is None:
            raise RuntimeError("Call setup() before activating music signals")
        return MusicSignalsDetector(
            sample_rate=self.sample_rate,
            block_size=self.audio_settings.hop_size,
            fft_size=plan.fft_size,
            window=plan.window,
            initial_values=None if previous is None else previous.values.copy(),
        )

    def _clear_window(self) -> None:
        """Fill the kept blocks with silence, for the first ones of a stream."""
        size = self.audio_settings.callback_size
        silence = np.zeros(size, dtype=np.float32)
        self._history.extend([silence] * (self._history.maxlen or 0))
        if self._window_buffer is None:
            return
        count = self.audio_settings.block_size // size
        self._window_blocks = deque([silence] * count, maxlen=count)
        waits = self._blocks_per_analysis > 1
        self._ready_blocks = [silence] * count if waits else self._window_blocks
        self._blocks_until_ready = self._blocks_per_analysis

    def keep_recent(self, seconds: float) -> None:
        """Keep references to the newest ``seconds`` of blocks; 0 stops and frees them."""
        blocks = math.ceil(seconds * self.sample_rate / self.audio_settings.callback_size)
        self._recent = deque(maxlen=blocks) if blocks > 0 else None

    def recent(self, seconds: float) -> np.ndarray:
        """A copy of the newest kept samples, at most ``seconds`` of them."""
        kept = self._recent
        # list() copies the references in one step, so the callback can't be midway.
        blocks = list(kept) if kept is not None else []
        count = math.ceil(seconds * self.sample_rate / self.audio_settings.callback_size)
        blocks = blocks[-count:] if count > 0 else []
        return np.concatenate(blocks) if blocks else np.zeros(0, dtype=np.float32)

    def remove_projection(self, projection: AudioProjection) -> None:
        """Retire a view after no active layer plan can reference it."""
        if not isinstance(projection, AudioProjection) or projection._owner is not self:
            raise ValueError("projection is not owned by this audio processor")
        if projection._token == self._primary_projection_token:
            raise ValueError("the primary projection cannot be removed")
        record = self._projection_records.pop(projection._token, None)
        if record is None:
            return
        record.transport.activate_epoch(record.epoch + 1)
        if self.sample_rate > 0:
            self._publish_worker_state(set())
    
    def setup(self) -> int:
        """
        Initialize FFT parameters based on audio device.
        
        Returns:
            Sample rate of the audio device
        
        Raises:
            RuntimeError: If audio device not found
        """
        # Query device to get native sample rate
        try:
            device_info = sd.query_devices(self.audio_settings.device, 'input')
        except ValueError as e:
            raise RuntimeError(f"Audio device '{self.audio_settings.device}' not found: {e}")
        
        detected_sample_rate = int(device_info['default_samplerate'])
        resolved_sample_rate = self.audio_settings.resolved_sample_rate
        if (
            resolved_sample_rate is not None
            and detected_sample_rate != resolved_sample_rate
        ):
            raise RuntimeError(
                "Audio device sample rate changed after source resolution: "
                f"{resolved_sample_rate} -> {detected_sample_rate}"
            )
        self.sample_rate = detected_sample_rate
        print(f"Using device: {device_info['name']} at {self.sample_rate} Hz")
        
        # Report frequency range
        candidate = self.analysis_candidate
        freq_min = candidate.min_freq
        freq_max = candidate.max_freq
        mode = "ZOOM MODE" if self.freq_settings.zoom_mode else "Full range"
        print(f"{mode}: {freq_min} Hz - {freq_max} Hz")
        
        # Initialize FFT parameters
        self.latest_samples = np.zeros(self.audio_settings.callback_size, dtype=np.float32)
        if self.audio_settings.analysis_method == "per_frequency":
            self._frequency_windows = FrequencyWindows(
                self.sample_rate, candidate.fft_size, self.audio_settings.window_cycles
            )
        plan = self.compile_analysis_candidate(candidate)
        primary = self._projection_record(self._primary_projection_token)
        primary.candidate = candidate
        primary.plan = plan
        self.active_plan = plan
        try:
            self.beats = BeatTracker(
                self.sample_rate, self.audio_settings.callback_size, candidate.fft_size
            )
        except ValueError:
            self.beats = None  # this capture's blocks don't suit it
        changed_tokens = {self._primary_projection_token}
        for token, record in self._projection_records.items():
            if token == self._primary_projection_token:
                continue
            record.plan = self.compile_analysis_candidate(record.candidate)
            changed_tokens.add(token)
        if self._signals_active:
            # A new detector is a new state: retire the old one's results too.
            self._signals_epoch += 1
            self._signals_transport.activate_epoch(self._signals_epoch)
            self._signals_detector = self._new_signals_detector()
        self._publish_worker_state(changed_tokens)
        
        # Check bin coverage
        empty_count = sum(len(indices) == 0 for indices in plan.bin_indices)
        if empty_count > 0:
            print(f"Warning: {empty_count} bins have no frequency coverage. "
                  f"Consider increasing FFT_SIZE.")
        
        return self.sample_rate
    
    def compile_analysis_candidate(
        self,
        candidate: StandardAnalysisCandidate,
    ) -> StandardAnalysisPlan:
        """Compile a candidate without changing the active runtime plan."""
        if self.sample_rate <= 0:
            raise RuntimeError("Call setup() before compiling an analysis candidate")
        return compile_standard_analysis_plan(candidate, self.sample_rate)

    def _publish_worker_state(self, changed_tokens: set[object]) -> None:
        """Atomically expose one transform and every compiled projection."""
        projections: list[_WorkerProjectionState] = []
        transform_key: Optional[tuple[int, int]] = None
        window: Optional[np.ndarray] = None
        fft_size = 0
        own: dict[LayerAnalysis, list[_WorkerProjectionState]] = {}
        for token, record in self._projection_records.items():
            plan = record.plan
            if plan is None:
                continue
            candidate_key = self._transform_key(record.candidate)
            analysis = record.analysis
            if analysis is not None:
                pass  # its window is its own
            elif transform_key is None:
                transform_key = candidate_key
                window = plan.window
                fft_size = plan.fft_size
            elif candidate_key != transform_key:
                raise RuntimeError("worker projections do not share one FFT transform")
            if token in changed_tokens:
                record.epoch += 1
                record.transport.activate_epoch(record.epoch)
            (projections if analysis is None else own.setdefault(analysis, [])).append(
                _WorkerProjectionState(
                    token=token,
                    plan=plan,
                    transport=record.transport,
                    epoch=record.epoch,
                    meter=record.meter,
                    idle=record.idle,
                )
            )
        if not projections or window is None:
            self._worker_state = None
            return
        signals = None
        detector = self._signals_detector
        if self._signals_active and detector is not None:
            signals = _WorkerSignalsState(
                detector=detector,
                transport=self._signals_transport,
                epoch=self._signals_epoch,
            )
        self._worker_state = _WorkerAnalysisState(
            fft_size=fft_size,
            window=window,
            projections=tuple(projections),
            signals=signals,
            frequency_windows=self._frequency_windows,
            layer_analyses=tuple(
                _WorkerLayerAnalysis(
                    self._layer_runner(analysis),
                    tuple(own[analysis]),
                    self._sound_parts() if analysis.part else None,
                )
                for analysis in sorted(own, key=lambda each: (each.block_size, each.cycles))
            ),
        )
        for analysis in tuple(self._layer_runners):
            if analysis not in own:
                del self._layer_runners[analysis]
        self._analysis_wake.set()

    def _layer_runner(self, analysis: LayerAnalysis) -> LayerAnalysisRunner:
        """The one runner of a layers' analysis, and what every one of them reads."""
        runner = self._layer_runners.get(analysis)
        if runner is None:
            fft_size = self.analysis_candidate.fft_size
            runner = LayerAnalysisRunner(
                analysis, self.sample_rate, fft_size, self.audio_settings.callback_size
            )
            self._shared_spectra()
            self._layer_runners[analysis] = runner
        return runner

    def _sound_parts(self) -> SoundParts:
        if self._parts is None:
            fft_size = self.analysis_candidate.fft_size
            self._parts_spectrum = np.zeros(fft_size // 2 + 1)
            self._parts = SoundParts(self.sample_rate, self.audio_settings.callback_size, fft_size)
        return self._parts

    def _shared_spectra(self) -> SharedSpectra:
        """The FFTs that layers' own analyses and the beat share, made at the first need."""
        if self._spectra is None:
            self._history_buffer = np.zeros(LONGEST_WINDOW, dtype=np.float32)
            self._spectra = SharedSpectra(self.analysis_candidate.fft_size)
        return self._spectra
    
    @staticmethod
    def _analyze_into(
        samples: np.ndarray,
        plan: StandardAnalysisPlan,
        destination: np.ndarray,
        meter: Optional[LevelMeter] = None,
    ) -> None:
        """Run the accepted standard FFT/projection directly into one fixed slot."""
        x = samples * plan.window
        X = np.fft.rfft(x, n=plan.fft_size)
        magnitudes = np.abs(X)

        AudioProcessor._project_into(
            magnitudes,
            plan,
            destination,
            meter,
        )

    @staticmethod
    def _project_into(
        magnitudes: np.ndarray,
        plan: StandardAnalysisPlan,
        destination: np.ndarray,
        meter: Optional[LevelMeter] = None,
    ) -> None:
        """Map one shared full spectrum into one configured 64-bin view.

        Each bar combines its bins by the plan's aggregation: mean, band energy
        ``sqrt(Σ|X|²)``, or max (D-012). The plan's per-bar floor is subtracted
        before weighting (D-005; fft-frequency-projection D-030); the weights also carry the method's full-scale normalization
        (D-031, D-037, D-038), so the result is in full-scale units.

        An armed ``meter`` sees the aggregated bars before the floor, in the raw
        units the floor is compiled into (fft-frequency-projection D-016).
        """

        AudioProcessor._read_bars(magnitudes, plan, destination)
        AudioProcessor._finish_bars(plan, destination, meter)

    @staticmethod
    def _read_bars(
        magnitudes: np.ndarray, plan: StandardAnalysisPlan, destination: np.ndarray
    ) -> None:
        """Combine each bar's bins, in the spectrum's raw units."""
        destination.fill(0)
        if plan.reading is not None:
            plan.reading.fill(magnitudes, destination)  # its allocations are named there
        elif len(plan.lit):
            # One call for all the bars: a Python loop over them took most of a block's
            # time with several ranges. Allocates one float64 per bar that has bins,
            # and for band energy one per bin in the range.
            bins = magnitudes[plan.span]
            if plan.aggregation == AGGREGATION_MEAN:
                bars = np.add.reduceat(bins, plan.cuts)
                np.divide(bars, plan.counts, out=bars)
            elif plan.aggregation == AGGREGATION_BAND_ENERGY:
                bars = np.add.reduceat(bins * bins, plan.cuts)
                np.sqrt(bars, out=bars)
            else:
                bars = np.maximum.reduceat(bins, plan.cuts)
            destination[plan.lit] = bars

    @staticmethod
    def _finish_bars(
        plan: StandardAnalysisPlan, destination: np.ndarray, meter: Optional[LevelMeter]
    ) -> None:
        if meter is not None and meter.armed:
            meter.accumulate(destination)
        np.subtract(destination, plan.bar_floor, out=destination)
        np.maximum(destination, 0, out=destination)
        np.multiply(destination, plan.bin_weights, out=destination)

    def _project_part(
        self,
        spectrum: np.ndarray,
        energy: np.ndarray,
        parts: SoundParts,
        analysis: LayerAnalysis,
        claimed: list[tuple[_WorkerProjectionState, np.ndarray]],
    ) -> None:
        """Fill slots with a part of the sound's bars, and behind them the whole sound's.

        Only the bins that a layer's bars read get the gains.

        The whole sound goes through the floor, the weights, and the level meter as always. Then
        the part gets its share of each bar, so the same floor holds for both.
        """
        left = self._parts_spectrum
        assert left is not None
        for projection, destination in claimed:
            plan = projection.plan
            count = len(destination) // 2
            part, whole = destination[:count], destination[count:]
            magnitudes = energy if plan.aggregation == AGGREGATION_BAND_ENERGY else spectrum
            bins = plan.span if plan.reading is None else slice(None)
            gains = parts.gains(analysis.part, analysis.cut, bins)
            np.multiply(magnitudes[bins], gains, out=left[bins])
            self._read_bars(left, plan, part)
            self._read_bars(magnitudes, plan, whole)
            np.divide(part, whole, out=part, where=whole > 0)
            self._finish_bars(plan, whole, projection.meter)
            np.multiply(part, whole, out=part)

    def _project_all(
        self,
        spectrum: np.ndarray,
        energy: np.ndarray,
        claimed: list[tuple[_WorkerProjectionState, np.ndarray]],
        signals: Optional[_WorkerSignalsState],
        signals_slot: Optional[np.ndarray],
        generation: int,
    ) -> None:
        """Fill every claimed slot from one analysis; band energy bars read ``energy``."""
        for projection, destination in claimed:
            plan = projection.plan
            self._project_into(
                energy if plan.aggregation == AGGREGATION_BAND_ENERGY else spectrum,
                plan,
                destination,
                projection.meter,
            )
        if signals is not None:
            values = signals.detector.process(spectrum, generation)
            if signals_slot is not None:
                np.copyto(signals_slot, values)

    def _process_latest_samples_once(self) -> bool:
        """Analyze the newest samples once for the launch, then for layers' own analyses and the beat.

        The launch's results are published first, so other analyses never delay them.
        """
        state = self._worker_state
        beats = self.beats
        beat_due = beats is not None and beats.due(self._block_count)
        due: list[tuple[_WorkerLayerAnalysis, list[_WorkerProjectionState]]] = []
        parts: Optional[SoundParts] = None
        if state is not None and (state.layer_analyses or beat_due):
            with self._sample_lock:
                count = self._block_count
                self._history_blocks[:] = self._history  # references only
            for own in state.layer_analyses:
                wanted = [each for each in own.projections if each.wanted]
                if wanted and own.parts is not None and own.parts.due(count):
                    parts = own.parts  # after every step, also when no analysis is due
                # A new projection gets its first result now: the panel waits for it,
                # and the next separate window could be 186 ms away.
                if wanted and (own.runner.due(count) or any(
                    each.transport.published_sequence == 0 for each in wanted
                )):
                    due.append((own, wanted))
        hears_all = bool(due) or parts is not None
        shared = self._shared_spectra() if hears_all or beat_due else None
        published = self._process_launch_analysis(shared)
        if hears_all:
            spectra, buffer = shared, self._history_buffer
            assert spectra is not None and buffer is not None
            np.concatenate(self._history_blocks, out=buffer)
            spectra.load(buffer, count)
            for own, wanted in due:
                published = self._process_layer_analysis(own, wanted, count) or published
            if parts is not None and parts.due(count):
                parts.hear(spectra, count)
        if beat_due:
            assert beats is not None and shared is not None
            if not hears_all and not shared.has(BEAT_WINDOW, count):
                # Only its own window is needed: one new array of 512 samples.
                blocks = BEAT_WINDOW // self.audio_settings.callback_size
                shared.load(np.concatenate(self._history_blocks[-blocks:]), count)
            beats.hear(shared.spectrum(BEAT_WINDOW), count)
        if published:
            self.published_analyses += 1
        return published

    def _process_layer_analysis(
        self,
        own: _WorkerLayerAnalysis,
        wanted: list[_WorkerProjectionState],
        count: int,
    ) -> bool:
        """Run one analysis of layers' own and publish its bars."""
        claimed = []
        for projection in wanted:
            destination = projection.transport.claim_write()
            if destination is not None:
                claimed.append((projection, destination))
        if not claimed:
            return False
        try:
            spectrum, energy = own.runner.analyze(
                self._spectra,
                count,
                any(
                    projection.plan.aggregation == AGGREGATION_BAND_ENERGY
                    for projection, _destination in claimed
                ),
            )
            if own.parts is not None:
                if own.parts.due(count):  # after this analysis, to share its FFTs
                    own.parts.hear(self._spectra, count)
                self._project_part(spectrum, energy, own.parts, own.runner.analysis, claimed)
            else:
                self._project_all(spectrum, energy, claimed, None, None, count)
        except BaseException:
            for projection, _destination in claimed:
                projection.transport.abort_claimed()
            raise
        published = False
        for projection, _destination in claimed:
            published = projection.transport.publish_claimed(projection.epoch) or published
        return published

    def _process_launch_analysis(self, spectra: Optional[SharedSpectra]) -> bool:
        """Analyze at most one newest sample generation without waiting.

        Only views that a visible layer or a level meter reads are filled, and without one
        nothing runs. A view that has nothing yet gets the newest window again, as the
        panel waits for it. ``spectra`` is given when layers' own analyses run next, to share its FFTs.
        """
        with self._sample_lock:
            samples = self.latest_samples
            generation = self.sample_generation
            ready_count = self._ready_count
            if self._window_blocks is not None:
                # References only (64 for 8192 samples in 128s), so the callback waits for no sample copy.
                self._worker_blocks[:] = self._ready_blocks

        state = self._worker_state
        if samples is None or state is None or not generation:
            return False
        signals = state.signals
        wanted = [each for each in state.projections if each.wanted]
        if generation <= self._last_seen_generation:
            wanted = [each for each in wanted if each.transport.empty]
            signals = None  # they heard it already
            if not wanted:
                return False
        elif not wanted and signals is None:
            self._last_seen_generation = generation
            return False

        self.skipped_generation_count += max(
            0,
            generation - self._last_seen_generation - 1,  # -1 for the same one again
        )
        self._last_seen_generation = generation
        if self._window_buffer is not None:
            # One copy of the window, into the worker's own buffer. It holds every
            # block, those the worker was too late to analyze on their own included.
            samples = np.concatenate(self._worker_blocks, out=self._window_buffer)

        claimed: list[tuple[_WorkerProjectionState, np.ndarray]] = []
        for projection in wanted:
            destination = projection.transport.claim_write()
            if destination is None:
                continue
            claimed.append((projection, destination))
        # Active signals run every analyzed block, even with every bar slot busy,
        # so their history stays continuous (D-014). Their own slot is optional.
        signals_slot = signals.transport.claim_write() if signals is not None else None
        if not claimed:
            # No bars this block, even if the signals run: the counter keeps
            # meaning bar starvation.
            self.skipped_generation_count += bool(wanted)
            if signals is None:
                return False

        try:
            if spectra is not None and self.audio_settings.block_size in WINDOW_SIZES:
                spectra.load(samples, ready_count)
            else:
                spectra = None
            if state.frequency_windows is not None:
                band_energy = any(
                    projection.plan.aggregation == AGGREGATION_BAND_ENERGY
                    for projection, _destination in claimed
                )
                spectrum, energy = state.frequency_windows.analyze(
                    samples, band_energy, spectra
                )
                self._project_all(spectrum, energy, claimed, signals, signals_slot, generation)
            elif spectra is not None:
                spectrum = np.abs(spectra.spectrum(self.audio_settings.block_size))
                self._project_all(spectrum, spectrum, claimed, signals, signals_slot, generation)
            elif signals is None and len(claimed) == 1:
                # Bars only: exactly the path that ran before signals existed.
                projection, destination = claimed[0]
                self._analyze_into(
                    samples,
                    projection.plan,
                    destination,
                    projection.meter,
                )
            else:
                # One FFT per block for every projection and the signals (D-013).
                x = samples * state.window
                spectrum = np.abs(np.fft.rfft(x, n=state.fft_size))
                self._project_all(spectrum, spectrum, claimed, signals, signals_slot, generation)
        except BaseException:
            for projection, _destination in claimed:
                projection.transport.abort_claimed()
            if signals_slot is not None:
                signals.transport.abort_claimed()  # type: ignore[union-attr]
            raise

        if claimed:
            self.last_analyzed_generation = generation
        published = False
        for projection, _destination in claimed:
            published = projection.transport.publish_claimed(
                projection.epoch
            ) or published
        if signals_slot is not None:
            published = signals.transport.publish_claimed(  # type: ignore[union-attr]
                signals.epoch  # type: ignore[union-attr]
            ) or published
        return published

    def _analysis_worker(self) -> None:
        """Consume only the newest callback generation and publish latest results."""
        try:
            while not self._analysis_stop.is_set():
                self._analysis_wake.wait()
                self._analysis_wake.clear()
                if self._analysis_stop.is_set():
                    break
                self._process_latest_samples_once()
        except BaseException as exc:
            self.worker_failure_count += 1
            self._worker_failure = exc
            self._analysis_stop.set()

    def _start_analysis_worker(self) -> None:
        if self._analysis_thread is not None:
            raise RuntimeError("analysis worker is already running")
        self._analysis_stop.clear()
        self._analysis_wake.clear()
        self._worker_failure = None
        worker = threading.Thread(
            target=self._analysis_worker,
            name="fft-analysis",
            daemon=True,
        )
        self._analysis_thread = worker
        try:
            worker.start()
        except BaseException:
            self._analysis_thread = None
            raise

    def _stop_analysis_worker(self, timeout: float = 1.0) -> None:
        worker = self._analysis_thread
        if worker is None:
            return
        self._analysis_stop.set()
        self._analysis_wake.set()
        worker.join(timeout=timeout)
        if worker.is_alive():
            raise RuntimeError("analysis worker did not stop within 1.0 seconds")
        self._analysis_thread = None

    def _raise_worker_failure(self) -> None:
        failure = self._worker_failure
        if failure is not None:
            raise RuntimeError("analysis worker failed") from failure

    def _audio_callback(self, indata, frames, time_info, status):
        """Copy and publish only the newest input block, then wake analysis."""
        column = indata[:, self.audio_settings.channel]
        if self._capture_scale is None:
            samples = column.copy()
        else:
            # astype copies; the published block is float32 whatever the capture.
            samples = column.astype(np.float32)
            samples *= self._capture_scale
        recent = self._recent
        if recent is not None:
            recent.append(samples)  # a reference; nothing writes to a published block
        with self._sample_lock:
            self.latest_samples = samples
            if status:
                self.callback_status_count += 1
            self.have_data = True
            self._history.append(samples)  # a reference
            self._block_count += 1
            ready = True
            if self._window_blocks is not None:
                self._window_blocks.append(samples)
                if self._blocks_per_analysis > 1:
                    self._blocks_until_ready -= 1
                    ready = not self._blocks_until_ready  # else part of a hop
                    if ready:
                        self._blocks_until_ready = self._blocks_per_analysis
                        self._ready_blocks[:] = self._window_blocks  # references only
            if ready:
                # One generation is one window ready to analyze, not always one callback.
                self.sample_generation += 1
                self._ready_count = self._block_count
        # A layer's own analysis, and the beat, may have a shorter hop than the launch's.
        beats = self.beats
        if ready or self._layer_runners or (beats is not None and beats.due(self._block_count)):
            self._analysis_wake.set()
    
    def start(self) -> None:
        """Start the audio input stream."""
        self._clear_window()  # nothing from before a stop
        # The stream opens with the settings' dtype; scale by the same one.
        self._capture_scale = _capture_scale(self.audio_settings.capture_dtype)
        self._start_analysis_worker()
        try:
            self._stream = sd.InputStream(
                device=self.audio_settings.device,
                channels=self.audio_settings.capture_channels,
                samplerate=self.sample_rate,
                blocksize=self.audio_settings.callback_size,
                latency=self.audio_settings.capture_latency,
                dtype=self.audio_settings.capture_dtype,
                callback=self._audio_callback
            )
            self._stream.start()
        except BaseException:
            stream = self._stream
            self._stream = None
            if stream is not None:
                try:
                    stream.close()
                finally:
                    self._stop_analysis_worker()
            else:
                self._stop_analysis_worker()
            raise
        print("Listening... Press CTRL-C to stop")
    
    def stop(self) -> None:
        """Stop the audio input stream."""
        stream = self._stream
        self._stream = None
        stream_failure = None
        if stream is not None:
            try:
                stream.stop()
            except BaseException as exc:
                stream_failure = exc
            finally:
                try:
                    stream.close()
                except BaseException as exc:
                    if stream_failure is None:
                        stream_failure = exc
        self._stop_analysis_worker()
        if stream_failure is not None:
            raise stream_failure
    
    def get_fft_magnitudes(self) -> Optional[np.ndarray]:
        """Lease the latest complete standard result for direct NumPy access."""
        self._raise_worker_failure()
        record = self._projection_record(self._primary_projection_token)
        if record.plan is None:
            raise RuntimeError("Call setup() before get_fft_magnitudes()")
        return record.transport.acquire_latest(record.epoch)

    def release_fft_magnitudes(self) -> None:
        """Release the standard result after render-thread scaling consumes it."""
        self._analysis_transport.release_latest()

    def read_levels(self) -> dict:
        """The primary projection's level window (fft-frequency-projection D-016).

        Control listener thread only. Returns ``{"frames": n, "bars": [...]}`` with
        each bar's pre-floor ``{peak, mean}`` in dBFS, or ``None`` for an empty
        bar, and starts a new window. The read arms the meter for ``ARM_SECONDS``.
        """
        return self._read_levels(self._primary_projection_token)

    def read_room(self) -> list[list[float]]:
        """The room's level across the whole range: ``[hz, decibels in 1 Hz]`` for each band.

        Control listener thread only, as :meth:`read_levels`, whose meter and window it uses.
        The level in a band of some width is that much energy times the width. So it is the
        same whatever the analysis window, and a layer's own can be worked out from it. A
        band without a reading, or too narrow to hold an FFT bin, is left out.
        """
        if self._room is None:
            self._room = self.create_projection(replace(
                self.analysis_candidate,
                min_freq=ROOM_HZ[0], max_freq=min(ROOM_HZ[1], self.sample_rate / 2.0),
                num_bins=ROOM_BANDS, aggregation=AGGREGATION_BAND_ENERGY,
                frequency_scale=FREQUENCY_SCALE_DEFAULT, bands=(),
            ), idle=True)
        plan = self._projection_record(self._room._token).plan
        if plan is None:
            raise RuntimeError("Call setup() before reading levels")
        bin_hz = self.sample_rate / plan.fft_size
        return [
            [round(float(indices.mean()) * bin_hz, 1),
             round(level["mean"] - 10.0 * math.log10(len(indices) * bin_hz), 1)]
            for indices, level in zip(plan.bin_indices, self._room.read_levels()["bars"])
            if level is not None
        ]

    def _read_levels(self, token: object) -> dict:
        record = self._projection_record(token)
        plan = record.plan
        if plan is None:
            raise RuntimeError("Call setup() before reading levels")
        peak, total, count = record.meter.read()
        return {
            "frames": count,
            "bars": level_bars(peak, total, count, plan.bin_indices, plan.spectrum_scale),
        }

    @property
    def analysis_sequence(self) -> int:
        """Number of complete standard frames published by the worker."""
        return self._analysis_transport.published_sequence

    @property
    def transport_drop_count(self) -> int:
        """Number of stale-epoch or no-writable-slot results dropped."""
        return sum(
            record.transport.transport_drop_count
            for record in self._projection_records.values()
        )

    @property
    def latest_analysis_publish_time_ns(self) -> int:
        """Monotonic publication time for opt-in result-age measurement."""
        return self._analysis_transport.published_time_ns

    @property
    def last_acquired_analysis_sequence(self) -> int:
        """Sequence of the exact result slot most recently leased by rendering."""
        return self._analysis_transport.last_acquired_sequence

    @property
    def last_acquired_analysis_publish_time_ns(self) -> int:
        """Publication time of the exact result slot most recently leased."""
        return self._analysis_transport.last_acquired_time_ns
    
    def __enter__(self):
        """Context manager entry."""
        self.setup()
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.stop()
        return False
