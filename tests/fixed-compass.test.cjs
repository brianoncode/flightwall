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
  for (const compass of [null, {}, 'fixed', { mode: 'auto' }, { mode: 'fixed' },
      { mode: 'fixed', heading: '90' }, { mode: 'fixed', heading: -1 },
      { mode: 'fixed', heading: 360 }, { mode: 'fixed', heading: Infinity }]) {
    assert.throws(() => instance.setConfig({ compass }), /compass\./);
  }
  assert.doesNotThrow(() => instance.setConfig({ compass: { mode: 'fixed', heading: 0 } }));
});

test('card sends a fixed heading only to the live view; north/default/history stay unchanged', async () => {
  for (const [config, expected] of [
    [{}, '/flightwall/test-token/'],
    [{ compass: { mode: 'north' } }, '/flightwall/test-token/'],
    [{ compass: { mode: 'fixed', heading: 0 } }, '/flightwall/test-token/?compass_heading=0'],
    [{ view: 'dome', kiosk: true, zoom: 12, compass: { mode: 'fixed', heading: 90.5 } },
      '/flightwall/test-token/?quiet=dome&zoom=12&compass_heading=90.5&kiosk=1'],
    [{ page: 'history', compass: { mode: 'fixed', heading: 180 } }, '/flightwall/test-token/history.html']
  ]) {
    const { instance, iframe } = card();
    instance.setConfig(config);
    await instance._load();
    assert.equal(iframe.src, expected);
  }
});
