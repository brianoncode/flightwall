// Exercise the actual board rendering and HA card configuration with minimal DOM stubs.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');
const component = path.join(__dirname, '../custom_components/flightwall');
const boardSrc = fs.readFileSync(path.join(component, 'www/board.js'), 'utf8');
const cardSrc = fs.readFileSync(path.join(component, 'frontend/flightwall-card.js'), 'utf8');
const board = import('data:text/javascript;base64,' + Buffer.from(boardSrc).toString('base64'));

test('fixed headings validate, including zero and fractional bearings', async () => {
  const { parseCompassHeading } = await board;
  for (const [input, expected] of [[0, 0], ['0', 0], ['90.5', 90.5], [359.9, 359.9]]) {
    assert.equal(parseCompassHeading(input), expected);
  }
  for (const input of [undefined, null, '', ' ', 'NaN', 'Infinity', Infinity, NaN, -1, 360, true, [], {}]) {
    assert.equal(parseCompassHeading(input), null);
  }
});

test('relative bearings wrap around north and retain the legacy north-up rotation', async () => {
  const { compassBearing } = await board;
  for (const [bearing, heading, expected] of [
    [45, null, 45], [315, null, 315], [90, 90, 0], [0, 90, -90], [180, 90, 90],
    [270, 90, -180], [5, 355, 10], [355, 5, -10], [245, 0, -115], [360, 90, -90]
  ]) assert.equal(compassBearing(bearing, heading), expected);
});

test('actual flyover dial renders relative arrow while keeping cardinal LOOK and elevation', async () => {
  const { FlightBoard } = await board;
  const x = Object.create(FlightBoard.prototype), fields = {}, tiles = {};
  x.flap = { querySelector: selector => fields[selector] ||= {
    textContent: '', setAttribute(key, value) { this[key] = value; }
  } };
  x._tiles = (id, text) => { tiles[id] = text; };
  const a = { id: 'one', cs: 'TEST123', brg: 45, elev: 32, alt: 4200, dist: 3 };
  x.compassHeading = null;
  assert.match(x._flapStatic(), />N<\/text>/);
  x.drawFlap(a, true);
  assert.equal(fields['.needle'].transform, 'rotate(45)');
  assert.equal(tiles.look, 'NORTHEAST');
  x.compassHeading = 90;
  assert.match(x._flapStatic(), />AHEAD<\/text>/);
  x.drawFlap(a, false);
  assert.equal(fields['.needle'].transform, 'rotate(-45)');
  assert.equal(tiles.look, 'NORTHEAST');
  assert.equal(fields['.el'].textContent, '32°');
  x.drawFlap({ ...a, brg: 180, elev: 82 }, false);
  assert.equal(fields['.needle'].transform, 'rotate(90)');
  assert.equal(tiles.look, 'OVERHEAD');
  assert.equal(fields['.el'].textContent, '82°');
});

function card() {
  let Card;
  vm.runInNewContext(cardSrc, {
    HTMLElement: class {},
    customElements: { get() {}, define(_, c) { Card = c; } },
    window: {}, console: { info() {} }, URLSearchParams,
    setTimeout() { return 1; }, clearTimeout() {}
  });
  const instance = new Card(), iframe = {};
  instance._size = () => {};
  instance._card = { classList: { remove() {} } };
  instance.shadowRoot = { querySelector: () => iframe };
  instance._hass = { connection: { sendMessagePromise: async () => ({ url: '/flightwall/test-token/' }) } };
  return { instance, iframe };
}

test('card validates fixed mode and numeric heading', () => {
  const { instance } = card();
  for (const compass of [null, {}, 'fixed', { mode: 'invalid' }, { mode: 'fixed' },
      { mode: 'fixed', heading: '90' }, { mode: 'fixed', heading: -1 },
      { mode: 'fixed', heading: 360 }, { mode: 'fixed', heading: Infinity }]) {
    assert.throws(() => instance.setConfig({ compass }), /compass\./);
  }
  assert.doesNotThrow(() => instance.setConfig({ compass: { mode: 'fixed', heading: 0 } }));
  assert.doesNotThrow(() => instance.setConfig({ compass: { mode: 'auto' } }));
  for (const compass of [{ mode: 'auto', heading: -1 }, { mode: 'auto', declination: '13' }, { mode: 'auto', declination: 181 }]) {
    assert.throws(() => instance.setConfig({ compass }), /compass\./);
  }
});

test('card sends a fixed heading only to the live view; north/default/history stay unchanged', async () => {
  for (const [config, expected] of [
    [{}, '/flightwall/test-token/'],
    [{ compass: { mode: 'north' } }, '/flightwall/test-token/'],
    [{ compass: { mode: 'fixed', heading: 0 } }, '/flightwall/test-token/?compass_heading=0'],
    [{ view: 'dome', kiosk: true, zoom: 12, compass: { mode: 'fixed', heading: 90.5 } },
      '/flightwall/test-token/?quiet=dome&zoom=12&compass_heading=90.5&kiosk=1'],
    [{ page: 'history', compass: { mode: 'fixed', heading: 180 } }, '/flightwall/test-token/history.html'],
    [{ compass: { mode: 'auto', heading: 44, declination: 12.8 } }, '/flightwall/test-token/?compass_mode=auto&compass_heading=44&compass_declination=12.8'],
    [{ compass: { mode: 'auto' } }, '/flightwall/test-token/?compass_mode=auto'],
    [{ page: 'history', compass: { mode: 'auto' } }, '/flightwall/test-token/history.html']
  ]) {
    const { instance, iframe } = card();
    instance.setConfig(config);
    await instance._load();
    assert.equal(iframe.src, expected);
  }
});

test('absolute orientation handles flat and upright portrait and screen rotation', async () => {
  const { orientationHeading } = await board;
  const event = (alpha, beta = 0, gamma = 0) => ({ absolute: true, alpha, beta, gamma });
  for (const [input, rotation, expected] of [
    [event(0), 0, 0], [event(270), 0, 90], [event(90), 0, 270],
    [event(90), 90, 0], [event(0, 90), 0, 0],
    [event(270, 90), 0, 90], [event(0, 0, 90), 90, 270],
  ]) assert.ok(Math.abs(((orientationHeading(input, rotation) - expected + 540) % 360) - 180) < 0.001);
  assert.equal(orientationHeading({ alpha: 0, beta: 0, gamma: 0 }), null);
  assert.equal(orientationHeading({ absolute: true, alpha: null, beta: 0, gamma: 0 }), null);
});

test('WebKit magnetic heading applies correction and rejects invalid readings', async () => {
  const { orientationHeading } = await board;
  assert.equal(orientationHeading({ webkitCompassHeading: 31 }, 0, 13), 44);
  assert.equal(orientationHeading({ webkitCompassHeading: 355 }, 0, 13), 8);
  assert.equal(orientationHeading({ webkitCompassHeading: 270 }, 90), 0);
  assert.equal(orientationHeading({ webkitCompassHeading: -1 }), null);
  assert.equal(orientationHeading({ webkitCompassHeading: 31, webkitCompassAccuracy: -1 }), null);
  assert.equal(orientationHeading({ webkitCompassHeading: 31, webkitCompassAccuracy: 50 }), null);
});

test('auto waits for permission, follows readings, falls back and cleans up', async () => {
  const { FlightBoard } = await board;
  const handlers = new Map(), docHandlers = new Map();
  const elements = [];
  const makeElement = () => ({
    handlers: {}, setAttribute() {}, remove() { this.removed = true; },
    addEventListener(name, cb) { this.handlers[name] = cb; }
  });
  const oldWindow = global.window, oldDocument = global.document;
  let permission = 'prompt', requests = 0;
  const w = {
    isSecureContext: true, screen: { orientation: { angle: 0 } },
    DeviceOrientationEvent: { requestPermission: async absolute => {
      assert.equal(absolute, true); requests++;
      if (permission === 'prompt') throw new Error('NotAllowedError');
      return permission;
    } },
    addEventListener: (k, v) => handlers.set(k, v), removeEventListener: k => handlers.delete(k)
  };
  global.window = w;
  global.document = {
    hidden: false, createElement: makeElement,
    addEventListener: (k, v) => docHandlers.set(k, v), removeEventListener: k => docHandlers.delete(k)
  };
  const x = Object.create(FlightBoard.prototype);
  x.root = { append: (...children) => elements.push(...children) };
  x.compassHeading = x.compassFallback = 44; x.compassDeclination = 13;
  x._refreshCompass = () => {};
  try {
    await x._startCompass();
    const [status, button] = elements;
    assert.equal(button.hidden, false);
    assert.equal(handlers.size, 0);
    assert.equal(requests, 1);
    permission = 'granted';
    await button.handlers.click({ stopPropagation() {} });
    assert.equal(requests, 2);
    assert.equal(button.hidden, true);
    handlers.get('deviceorientation')({ webkitCompassHeading: 340 });
    assert.equal(x.compassHeading, 353);
    handlers.get('deviceorientation')({ webkitCompassHeading: 350 });
    x._stepCompass();
    assert.equal(x.compassHeading, 357.5);
    handlers.get('deviceorientation')({ webkitCompassHeading: -1 });
    assert.equal(x.compassHeading, 44);
    assert.match(status.textContent, /unavailable.*fixed heading/);
    x._stopCompass();
    assert.equal(handlers.size, 0); assert.equal(docHandlers.size, 0);
    assert.ok(elements.every(e => e.removed));
    // A reload with retained permission should subscribe without a click.
    elements.length = 0;
    await x._startCompass();
    assert.equal(requests, 3);
    assert.equal(elements[1].hidden, true);
    assert.ok(handlers.has('deviceorientation'));
    handlers.get('deviceorientation')({ webkitCompassHeading: 31 });
    assert.equal(x.compassHeading, 44);
    assert.equal(elements[0].hidden, true);
    x._stopCompass();
    permission = 'denied'; elements.length = 0;
    await x._startCompass();
    assert.equal(elements[1].hidden, false);
    await elements[1].handlers.click({ stopPropagation() {} });
    assert.match(elements[0].textContent, /permission denied/);
    assert.equal(x.compassHeading, 44);
    assert.equal(handlers.size, 0);
    x._stopCompass();
  } finally {
    if (x._stopCompass) x._stopCompass();
    global.window = oldWindow; global.document = oldDocument;
  }
});
