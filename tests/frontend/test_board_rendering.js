// Eclipse: Second Dawn - Frontend Board Rendering Tests
// Runs in Node.js: node tests/frontend/test_board_rendering.js
//
// Tests coordinate math, orientation rendering, entity rendering, and
// hidden/public state visibility rules.

'use strict';

const assert = require('assert');
const path   = require('path');

// ---------------------------------------------------------------------------
// Minimal DOM stub so the modules can be require()'d without a browser
// ---------------------------------------------------------------------------
global.document = {
    createElementNS: (ns, tag) => ({
        tag,
        attrs: {},
        children: [],
        setAttribute(k, v) { this.attrs[k] = v; },
        getAttribute(k)    { return this.attrs[k]; },
        appendChild(child) { this.children.push(child); return child; },
        set textContent(v) { this._text = v; },
        get textContent()  { return this._text || ''; },
        style: {},
    }),
};
global.module = module;

const HexRenderer  = require(path.join(__dirname, '../../frontend/hex_renderer.js'));
const RenderModels = require(path.join(__dirname, '../../frontend/render_models.js'));

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
let passed = 0;
let failed = 0;

function test(name, fn) {
    try {
        fn();
        console.log(`  PASS  ${name}`);
        passed++;
    } catch (err) {
        console.error(`  FAIL  ${name}`);
        console.error(`        ${err.message}`);
        failed++;
    }
}

function approx(a, b, tol = 0.001) {
    return Math.abs(a - b) < tol;
}

// ---------------------------------------------------------------------------
// Coordinate math tests
// ---------------------------------------------------------------------------
console.log('\nCoordinate math');

test('axialToPixel origin stays at 0,0 when q=0, r=0', () => {
    const { x, y } = HexRenderer.axialToPixel(0, 0, 50);
    assert.ok(approx(x, 0) && approx(y, 0));
});

test('axialToPixel q=1, r=0 moves right for flat-top hex', () => {
    const { x } = HexRenderer.axialToPixel(1, 0, 50);
    assert.ok(x > 0, `Expected x > 0 but got ${x}`);
});

test('axialToPixel q=0, r=1 moves down', () => {
    const { y } = HexRenderer.axialToPixel(0, 1, 50);
    assert.ok(y > 0, `Expected y > 0 but got ${y}`);
});

test('axialToPixel is consistent with size scaling', () => {
    const p1 = HexRenderer.axialToPixel(2, 3, 50);
    const p2 = HexRenderer.axialToPixel(2, 3, 100);
    assert.ok(approx(p2.x, p1.x * 2) && approx(p2.y, p1.y * 2));
});

test('axialRound rounds 0.4,0.4 to 0,0', () => {
    const { q, r } = HexRenderer.axialRound(0.4, 0.4);
    assert.strictEqual(q, 0);
    assert.strictEqual(r, 0);
});

test('axialRound rounds 0.6,0 to 1,0', () => {
    const { q } = HexRenderer.axialRound(0.6, 0.0);
    assert.strictEqual(q, 1);
});

test('pixelToAxial is inverse of axialToPixel', () => {
    const q0 = 3, r0 = -2, size = 60;
    const { x, y } = HexRenderer.axialToPixel(q0, r0, size);
    const { q, r } = HexRenderer.pixelToAxial(x, y, size);
    assert.ok(approx(q, q0) && approx(r, r0));
});

test('hexCorners returns 6 corners', () => {
    const corners = HexRenderer.hexCorners(0, 0, 50);
    assert.strictEqual(corners.length, 6);
});

test('hexCorners all corners at distance size from center', () => {
    const size = 50;
    const corners = HexRenderer.hexCorners(0, 0, size);
    for (const c of corners) {
        const dist = Math.hypot(c.x, c.y);
        assert.ok(approx(dist, size, 0.01), `Corner dist ${dist} != size ${size}`);
    }
});

// ---------------------------------------------------------------------------
// Orientation / wormhole rendering tests
// ---------------------------------------------------------------------------
console.log('\nOrientation and wormhole rendering');

test('renderWormholes applies rotation offset to edge indices', () => {
    const g = document.createElementNS('', 'g');
    // Edge 0, rotation 0 -> angleDeg 0 -> cos(0)=1, sin(0)=0 -> x positive
    HexRenderer.renderWormholes(g, [0], 0, 0, 50, 0);
    const wh = g.children[0];
    assert.ok(parseFloat(wh.attrs.cx) > 0, 'Wormhole at edge 0 should have cx > 0');
});

test('renderWormholes with rotation 1 shifts edge 0 by 60 degrees', () => {
    const g0 = document.createElementNS('', 'g');
    const g1 = document.createElementNS('', 'g');
    HexRenderer.renderWormholes(g0, [0], 0, 0, 50, 0);
    HexRenderer.renderWormholes(g1, [0], 0, 0, 50, 1);
    // With rotation=1, edge 0 becomes edge 1 -> different angle -> different cx
    const cx0 = parseFloat(g0.children[0].attrs.cx);
    const cx1 = parseFloat(g1.children[0].attrs.cx);
    assert.ok(Math.abs(cx0 - cx1) > 0.1, 'Rotation should shift wormhole position');
});

test('renderWormholes places wormhole at correct distance from center', () => {
    const g = document.createElementNS('', 'g');
    const size = 50;
    HexRenderer.renderWormholes(g, [0], 0, 0, size, 0);
    const cx = parseFloat(g.children[0].attrs.cx);
    const cy = parseFloat(g.children[0].attrs.cy);
    const dist = Math.hypot(cx, cy);
    assert.ok(approx(dist, size * 0.8, 1), `Expected dist≈${size * 0.8} got ${dist}`);
});

// ---------------------------------------------------------------------------
// Entity rendering tests
// ---------------------------------------------------------------------------
console.log('\nEntity rendering');

test('renderInfluenceDisc creates two circles (outer disc + inner cutout)', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderInfluenceDisc(g, 0, 0, 0, 50);
    assert.strictEqual(g.children.length, 2);
    assert.strictEqual(g.children[0].tag, 'circle');
    assert.strictEqual(g.children[1].tag, 'circle');
});

test('renderInfluenceDisc outer ring is larger than inner hole', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderInfluenceDisc(g, 0, 0, 0, 50);
    const outerR = parseFloat(g.children[0].attrs.r);
    const innerR = parseFloat(g.children[1].attrs.r);
    assert.ok(outerR > innerR, `Outer r ${outerR} should be > inner r ${innerR}`);
});

test('renderDiscoveryToken creates a diamond polygon', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderDiscoveryToken(g, 0, 0, 50);
    assert.strictEqual(g.children.length, 1);
    assert.strictEqual(g.children[0].tag, 'polygon');
    assert.ok(g.children[0].attrs.class.includes('discovery-token'));
});

test('renderPrintedVP creates a text element with the VP value', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderPrintedVP(g, 3, 0, 0, 50);
    assert.strictEqual(g.children.length, 1);
    assert.strictEqual(g.children[0].tag, 'text');
    assert.strictEqual(g.children[0].textContent, 3);
});

test('renderNPCEntities uses circle for ancient', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderNPCEntities(g, [{ id: 1, type: 'ancient', hp: 1 }], 0, 0, 50);
    const shapes = g.children.filter(c => c.tag === 'circle');
    assert.ok(shapes.length >= 1, 'Expected at least one circle for ancient');
});

test('renderNPCEntities uses circle for guardian', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderNPCEntities(g, [{ id: 1, type: 'guardian', hp: 2 }], 0, 0, 50);
    const shapes = g.children.filter(c => c.tag === 'circle');
    assert.ok(shapes.length >= 1);
});

test('renderNPCEntities uses polygon (diamond) for GCDS', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderNPCEntities(g, [{ id: 1, type: 'gcds', hp: 5 }], 0, 0, 50);
    const shapes = g.children.filter(c => c.tag === 'polygon');
    assert.ok(shapes.length >= 1, 'Expected at least one polygon for GCDS');
});

test('renderNPCEntities sets data-npc-type attribute correctly', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderNPCEntities(g, [{ id: 1, type: 'guardian', hp: 2 }], 0, 0, 50);
    const el = g.children.find(c => c.attrs['data-npc-type'] === 'guardian');
    assert.ok(el, 'Expected element with data-npc-type=guardian');
});

test('renderPlayerShips creates a triangle for each player group', () => {
    const g = document.createElementNS('', 'g');
    const ships = [
        { id: 1, shipType: 'interceptor', playerId: 10, colorIdx: 0, hp: 1 },
        { id: 2, shipType: 'cruiser',     playerId: 10, colorIdx: 0, hp: 2 },
    ];
    HexRenderer.renderPlayerShips(g, ships, 0, 0, 50, {});
    const triangles = g.children.filter(c => c.tag === 'polygon');
    assert.strictEqual(triangles.length, 1, 'One triangle per player group');
});

test('renderPlayerShips shows count badge when multiple ships', () => {
    const g = document.createElementNS('', 'g');
    const ships = [
        { id: 1, shipType: 'interceptor', playerId: 10, colorIdx: 0, hp: 1 },
        { id: 2, shipType: 'interceptor', playerId: 10, colorIdx: 0, hp: 1 },
    ];
    HexRenderer.renderPlayerShips(g, ships, 0, 0, 50, {});
    const badges = g.children.filter(c => c.tag === 'text');
    assert.ok(badges.length >= 1, 'Expected count badge for multiple ships');
});

test('renderOrbitals creates a circle (ring) per orbital', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderOrbitals(g, [{ id: 1, ownerId: 10, colorIdx: 0 }], 0, 0, 50);
    const circles = g.children.filter(c => c.tag === 'circle');
    assert.strictEqual(circles.length, 1);
    assert.ok(g.children[0].attrs.class.includes('orbital'));
});

test('renderOrbitals ring has fill=none (hollow)', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderOrbitals(g, [{ id: 1, ownerId: 10, colorIdx: 0 }], 0, 0, 50);
    assert.strictEqual(g.children[0].attrs.fill, 'none');
});

test('renderMonoliths creates a rect per monolith', () => {
    const g = document.createElementNS('', 'g');
    HexRenderer.renderMonoliths(g, [{ id: 1, ownerId: 10, colorIdx: 0 }], 0, 0, 50);
    const rects = g.children.filter(c => c.tag === 'rect');
    assert.strictEqual(rects.length, 1);
    assert.ok(g.children[0].attrs.class.includes('monolith'));
});

// ---------------------------------------------------------------------------
// Hidden / public state visibility rules
// ---------------------------------------------------------------------------
console.log('\nHidden/public state visibility rules');

const exploredTile = {
    id: 1, q: 0, r: 0, tileType: 'inner', tileTemplateId: 'A',
    rotation: 0, isExplored: true, ownerPlayerId: null,
    printedVp: 2, hasDiscoveryToken: false,
    system: null, playerShips: [], npcEntities: [], orbitals: [], monoliths: [],
};

const unexploredTile = {
    ...exploredTile, isExplored: false, hasDiscoveryToken: true,
};

test('isTileInfoPublic returns true for explored tile', () => {
    assert.ok(RenderModels.isTileInfoPublic(exploredTile));
});

test('isTileInfoPublic returns false for unexplored tile', () => {
    assert.ok(!RenderModels.isTileInfoPublic(unexploredTile));
});

test('isDiscoveryTokenVisible is true when hasDiscoveryToken=true', () => {
    assert.ok(RenderModels.isDiscoveryTokenVisible(unexploredTile));
});

test('isDiscoveryTokenVisible is false when hasDiscoveryToken=false', () => {
    assert.ok(!RenderModels.isDiscoveryTokenVisible(exploredTile));
});

test('areNPCsVisible is true for explored tile', () => {
    assert.ok(RenderModels.areNPCsVisible(exploredTile));
});

test('areNPCsVisible is false for unexplored tile', () => {
    assert.ok(!RenderModels.areNPCsVisible(unexploredTile));
});

// ---------------------------------------------------------------------------
// RenderModels.normaliseTile tests
// ---------------------------------------------------------------------------
console.log('\nRenderModels.normaliseTile');

const rawTile = {
    id: 42, q: 1, r: -1, tile_type: 'inner', tile_template_id: 'B',
    rotation: 2, is_explored: true, owner_player_id: 7,
    printed_vp: 3, has_discovery_token: false,
    system: { id: 5, name: 'Orion', planets: [], wormholes: [0, 3], ancient_ships_count: 1 },
    ships: [
        { id: 10, ship_type: 'interceptor', player_id: 7, hp_remaining: 1, is_ancient: false, npc_type: null },
        { id: 20, ship_type: 'ancient',      player_id: null, hp_remaining: 2, is_ancient: true, npc_type: 'ancient' },
        { id: 30, ship_type: 'guardian',     player_id: null, hp_remaining: 3, is_ancient: false, npc_type: 'guardian' },
    ],
    structures: [
        { id: 100, structure_type: 'orbital',  owner_player_id: 7 },
        { id: 101, structure_type: 'monolith', owner_player_id: 7 },
    ],
};

const playerIndexMap = { 7: 2 };
const norm = RenderModels.normaliseTile(rawTile, playerIndexMap);

test('normaliseTile maps snake_case fields to camelCase', () => {
    assert.strictEqual(norm.isExplored, true);
    assert.strictEqual(norm.ownerPlayerId, 7);
    assert.strictEqual(norm.printedVp, 3);
    assert.strictEqual(norm.tileType, 'inner');
    assert.strictEqual(norm.rotation, 2);
});

test('normaliseTile assigns owner color index from playerIndexMap', () => {
    assert.strictEqual(norm.ownerColorIdx, 2);
});

test('normaliseTile splits NPC ships into npcEntities', () => {
    assert.strictEqual(norm.npcEntities.length, 2);
    assert.ok(norm.npcEntities.every(e => e.type !== undefined));
});

test('normaliseTile splits player ships into playerShips', () => {
    assert.strictEqual(norm.playerShips.length, 1);
    assert.strictEqual(norm.playerShips[0].playerId, 7);
});

test('normaliseTile separates orbitals from monoliths', () => {
    assert.strictEqual(norm.orbitals.length, 1);
    assert.strictEqual(norm.monoliths.length, 1);
});

test('normaliseTile orbitals carry owner color index', () => {
    assert.strictEqual(norm.orbitals[0].colorIdx, 2);
});

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------
console.log(`\n${passed} passed, ${failed} failed\n`);
if (failed > 0) {
    process.exit(1);
}
