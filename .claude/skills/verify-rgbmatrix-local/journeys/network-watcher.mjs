// Real page and navigation, mocked observation and panel APIs. Never launches a
// local child or scans the LAN. Proves UI behavior, not scanner/panel hardware.
export default async function (ctx) {
  const {page, step, check, base} = ctx;
  const now = 2000000000;
  const device = {mac: '02:00:00:00:00:01', ip: '192.0.2.2', name: 'Test phone',
    kind: 'device', type: 'Unknown', type_reason: '', model: '', maker: '',
    services: [], private: true, present: true, iphone: false, marked_iphone: false,
    arrived: now - 120, first_seen: now - 120, last_seen: now - 5,
    arrival_seen: true, away_before: null, visits: 1};
  const watcher = {enabled: true, running: true, stale: false, now, scans: 4, count: 1,
    network: '192.0.2.0/24', scan_interval: 60, last_scan_at: now - 5,
    scanning: false, warming_up: false, remembers: true, devices: [device], away: [], events: []};
  let status = {state: 'idle', visualization_id: null, run_id: null};
  const launches = [], stops = [], actions = [], marks = [];
  let failRead = false;
  let switchOnStop = false;
  ctx.allowConsole.push(/Failed to load resource:.*503/);
  ctx.allowConsole.push(/Failed to load resource:.*409/);
  await page.route('**/api/v1/network-watcher', route => route.fulfill(failRead
    ? {status: 503, json: {error: 'Temporarily unavailable'}} : {json: watcher}));
  await page.route('**/api/v1/network-watcher/actions', route => {
    const body = route.request().postDataJSON();
    if (body.action === 'alert_on_join') {
      watcher.alert_on_join = body.args.enabled;
      return route.fulfill({json: watcher});
    }
    marks.push(body);
    device.marked_iphone = body.args.iphone;
    device.iphone = body.args.iphone;
    return route.fulfill({json: watcher});
  });
  await page.route('**/api/v1/status', route => route.fulfill({json: status}));
  await page.route('**/api/v1/run', route => {
    launches.push(route.request().postDataJSON());
    status = {state: 'running', visualization_id: 'network_watcher', run_id: 'fake-watcher'};
    return route.fulfill({json: status});
  });
  await page.route('**/api/v1/network-watcher/panel/stop', route => {
    const body = route.request().postDataJSON();
    check(body.run_id === 'fake-watcher', 'stop missing watcher run ID');
    if (switchOnStop) {
      status = {state: 'running', visualization_id: 'fft', run_id: 'replacement-fft'};
      return route.fulfill({status: 409, json: {error: 'The panel program changed. Refresh and try again.'}});
    }
    stops.push(status.visualization_id);
    status = {state: 'idle', visualization_id: null, run_id: null};
    return route.fulfill({json: status});
  });
  await page.route('**/api/v1/runtime/actions', route => {
    actions.push(route.request().postDataJSON());
    return route.fulfill({json: {state: {}}});
  });
  const line = page.locator('#watcher-status');
  const panel = page.getByRole('region', {name: 'Panel display'});
  const noLaunch = () => check(launches.length === 0 && stops.length === 0, 'navigation changed panel');

  await step('home Network navigation shows observation with panel idle', async () => {
    await page.goto(base + '/', {waitUntil: 'networkidle'});
    await page.getByRole('link', {name: 'Network', exact: true}).click();
    await line.filter({hasText: '1 device on'}).waitFor();
    check((await page.locator('#watcher-timing').innerText()).includes('60 seconds'), 'cadence missing');
    check(await panel.getByRole('button', {name: 'Show on panel'}).isEnabled(), 'show disabled');
    noLaunch();
  });
  await step('existing program card reaches the same passive screen', async () => {
    await page.getByRole('link', {name: '‹ Programs'}).click();
    await page.locator('#program-list').getByRole('link', {name: /Network Watcher/}).click();
    await line.filter({hasText: '1 device on'}).waitFor();
    check(new URL(page.url()).pathname === '/programs/network_watcher', 'legacy entry missing');
    noLaunch();
  });
  await step('data remains available while FFT is on the panel', async () => {
    status = {state: 'running', visualization_id: 'fft', run_id: 'fake-fft'};
    await page.reload({waitUntil: 'networkidle'});
    check((await panel.innerText()).includes('fft'), 'FFT status missing');
    check(await panel.getByRole('button', {name: 'Test alert'}).isHidden(), 'test offered for FFT');
    await page.locator('summary').filter({hasText: 'Test phone'}).click();
    check((await page.getByRole('definition').allTextContents()).includes('192.0.2.2'), 'device details missing');
    noLaunch();
  });
  await step('mark an iPhone while FFT runs and read it back after reload', async () => {
    await page.getByRole('button', {name: 'This is an iPhone'}).click();
    await page.getByRole('button', {name: 'Not an iPhone'}).waitFor();
    check(marks.length === 1 && marks[0].action === 'mark_iphone', 'mark did not use watcher API');
    check(status.visualization_id === 'fft', 'mark changed the panel');
    await page.reload({waitUntil: 'networkidle'});
    await page.getByRole('heading', {name: 'iPhones', exact: true}).waitFor();
    check((await page.locator('#watcher-devices').innerText()).includes('Test phone arrived'), 'mark not read back');
    noLaunch();
  });
  await step('display options are reachable and offer no scan settings', async () => {
    await panel.getByRole('link', {name: 'Display options ›'}).click();
    await page.getByRole('heading', {name: 'Network Watcher', level: 1}).waitFor();
    check(new URL(page.url()).pathname === '/programs/network_watcher/display', 'wrong options page');
    const options = await page.locator('#options').innerText();
    check(/alert for/i.test(options), 'alert choice missing');
    check(!/scan interval|forget/i.test(options), 'ignored scan settings offered');
    noLaunch();
    await page.goBack({waitUntil: 'networkidle'});
    await line.filter({hasText: '1 device on'}).waitFor();
  });
  await step('join alert turns on, survives a reload, and turns off', async () => {
    await panel.getByRole('button', {name: 'joins network: Off'}).click();
    await panel.getByRole('button', {name: 'joins network: On'}).waitFor();
    await page.reload({waitUntil: 'networkidle'});
    await panel.getByRole('button', {name: 'joins network: On'}).click();
    await panel.getByRole('button', {name: 'joins network: Off'}).waitFor();
    check(watcher.alert_on_join === false, 'alert setting not sent');
    noLaunch();
  });
  await step('only an explicit click shows watcher on the panel', async () => {
    await panel.getByRole('button', {name: 'Show on panel'}).click();
    await panel.getByRole('button', {name: 'Stop panel display'}).waitFor();
    check(launches.length === 1 && launches[0].visualization_id === 'network_watcher', 'wrong launch');
    check(Object.keys(launches[0].parameters).length === 0, 'unexpected parameters');
  });
  await step('test alert targets only the watcher run', async () => {
    await panel.getByRole('button', {name: 'Test alert'}).click();
    await page.locator('#message').filter({hasText: 'Test alert requested'}).waitFor();
    check(actions.length === 1 && actions[0].run_id === 'fake-watcher' && actions[0].action === 'test_alert', 'wrong test target');
  });
  await step('stop display leaves observation visible', async () => {
    await panel.getByRole('button', {name: 'Stop panel display'}).click();
    await panel.getByRole('button', {name: 'Show on panel'}).waitFor();
    check(stops.join() === 'network_watcher', 'stopped another program');
    check((await line.innerText()).includes('1 device on'), 'observation lost');
  });
  await step('a concurrent switch to FFT rejects the stop and refreshes panel status', async () => {
    await panel.getByRole('button', {name: 'Show on panel'}).click();
    await panel.getByRole('button', {name: 'Stop panel display'}).waitFor();
    switchOnStop = true;
    await panel.getByRole('button', {name: 'Stop panel display'}).click();
    await page.locator('#message').filter({hasText: 'The panel program changed'}).waitFor();
    await page.locator('#panel-status').filter({hasText: 'fft'}).waitFor();
    check(status.visualization_id === 'fft' && stops.length === 1, 'replacement program was stopped');
  });
  await step('scan errors and stale data stay visible', async () => {
    watcher.stale = true;
    watcher.error = 'No local interface';
    await page.locator('#watcher-warning').filter({hasText: 'No local interface'}).waitFor({timeout: 12000});
    check((await page.locator('#watcher-warning').innerText()).includes('stale'), 'stale not reported');
    check((await page.locator('#watcher-devices').innerText()).includes('Test phone'), 'last data disappeared');
  });
  await step('connection failure retains data and polling recovers', async () => {
    failRead = true;
    await page.locator('#watcher-warning').filter({hasText: 'Connection lost'}).waitFor({timeout: 12000});
    failRead = false;
    watcher.stale = false;
    watcher.error = null;
    watcher.scanning = true;
    await line.filter({hasText: 'scanning now'}).waitFor({timeout: 12000});
    check(await page.locator('#watcher-warning').isHidden(), 'recovery did not clear error');
    check(launches.length === 2 && stops.length === 1, 'polling changed the panel');
  });
}
