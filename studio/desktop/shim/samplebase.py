"""The driver checkout's ``samplebase``, for a computer without that checkout."""

from __future__ import annotations

from my_programs.dsa_visualizations.native_matrix import NativeMatrixApp


class SampleBase(NativeMatrixApp):
    """Parses the shared panel flags, makes the matrix, and calls ``run``."""

    def __init__(self, *_args: object, **_kwargs: object) -> None:
        super().__init__()

    def process(self) -> bool:
        self.process_args()
        if not self.initialize_matrix():
            return False
        self.run()
        return True

    def run(self) -> None:
        raise NotImplementedError
