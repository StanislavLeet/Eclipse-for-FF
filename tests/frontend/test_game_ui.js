/**
 * Eclipse: Second Dawn - Frontend Game UI Tests
 * Tests for: actions.js, panels.js, combat_log_view.js, diplomacy_panel.js, api.js
 *
 * Run with Node.js: node tests/frontend/test_game_ui.js
 */
'use strict';

const assert = require('assert');
const path   = require('path');
const fs     = require('fs');

// -----------------------------------------------------------------------
// Minimal browser stubs
// -----------------------------------------------------------------------

function makeSvgElement(tag) {
    return {
        tagName: tag,
        _attrs: {},
        _children: [],
        setAttribute(k, v) { this._attrs[k] = v; },
        getAttribute(k) { return this._attrs[k] ?? null; },
        appendChild(child) { this._children.push(child); return child; },
        addEventListener() {},
        style: {},
        innerHTML: '',
        querySelectorAll() { return []; },
    };
}

global.document = {
    createElementNS(_, tag) { return makeSvgElement(tag); },
    createElement(tag) { return makeSvgElement(tag); },
    getElementById(id) { return null; },
};
global.window = {};
global.fetch  = async () => ({ ok: true, json: async () => ({}) });

// -----------------------------------------------------------------------
// Module loading
// -----------------------------------------------------------------------

const ROOT = path.join(__dirname, '..', '..');
const FE   = path.join(ROOT, 'frontend');

function load(name) {
    return require(path.join(FE, name));
}

const EclipseAPI    = load('api.js');
const CombatLogView = load('combat_log_view.js');
const DiplomacyPanel = load('diplomacy_panel.js');

// -----------------------------------------------------------------------
// Helper
// -----------------------------------------------------------------------

let passed = 0, failed = 0;

function test(name, fn) {
    try {
        fn();
        console.log('  PASS:', name);
        passed++;
    } catch (e) {
        console.error('  FAIL:', name);
        console.error('       ', e.message);
        failed++;
    }
}

// -----------------------------------------------------------------------
// EclipseAPI surface tests
// -----------------------------------------------------------------------

console.log('\n-- EclipseAPI --');

test('has diplomacy methods', () => {
    assert.strictEqual(typeof EclipseAPI.getDiplomacy, 'function');
    assert.strictEqual(typeof EclipseAPI.getPlayerDiplomacy, 'function');
    assert.strictEqual(typeof EclipseAPI.getDiplomacyVP, 'function');
    assert.strictEqual(typeof EclipseAPI.proposeDiplomacy, 'function');
    assert.strictEqual(typeof EclipseAPI.acceptDiplomacy, 'function');
    assert.strictEqual(typeof EclipseAPI.breakDiplomacy, 'function');
});

test('has combat log methods', () => {
    assert.strictEqual(typeof EclipseAPI.getCombatLogs, 'function');
    assert.strictEqual(typeof EclipseAPI.retreatShip, 'function');
});

test('has core auth and game methods', () => {
    assert.strictEqual(typeof EclipseAPI.login, 'function');
    assert.strictEqual(typeof EclipseAPI.register, 'function');
    assert.strictEqual(typeof EclipseAPI.createGame, 'function');
    assert.strictEqual(typeof EclipseAPI.getMap, 'function');
    assert.strictEqual(typeof EclipseAPI.getScores, 'function');
    assert.strictEqual(typeof EclipseAPI.submitAction, 'function');
});

test('setToken / getToken round-trip', () => {
    EclipseAPI.setToken('test-token-xyz');
    assert.strictEqual(EclipseAPI.getToken(), 'test-token-xyz');
    EclipseAPI.setToken(null);
});

// -----------------------------------------------------------------------
// CombatLogView tests
// -----------------------------------------------------------------------

console.log('\n-- CombatLogView --');

test('exports required functions', () => {
    assert.strictEqual(typeof CombatLogView.render, 'function');
    assert.strictEqual(typeof CombatLogView.renderInto, 'function');
    assert.strictEqual(typeof CombatLogView.renderRewardSummary, 'function');
    assert.strictEqual(typeof CombatLogView._renderEntry, 'function');
    assert.strictEqual(typeof CombatLogView._renderCombatBlock, 'function');
});

test('_renderEntry handles plain string', () => {
    const html = CombatLogView._renderEntry('Ship fires cannon');
    assert.ok(html.includes('Ship fires cannon'));
    assert.ok(html.includes('<li'));
    assert.ok(html.includes('combat-entry'));
});

test('_renderEntry handles typed cannon_salvo entry', () => {
    const html = CombatLogView._renderEntry({ type: 'cannon_salvo', text: 'Player A fires' });
    assert.ok(html.includes('entry-cannon_salvo'));
    assert.ok(html.includes('Player A fires'));
    // icon present
    assert.ok(html.includes('💥'));
});

test('_renderEntry handles missile_salvo entry', () => {
    const html = CombatLogView._renderEntry({ type: 'missile_salvo', text: 'Missiles away' });
    assert.ok(html.includes('entry-missile_salvo'));
    assert.ok(html.includes('🚀'));
});

test('_renderEntry shows reputation badge', () => {
    const html = CombatLogView._renderEntry({
        type: 'reputation', text: 'Rep tile awarded', tiles_awarded: 2
    });
    assert.ok(html.includes('reputation-reward'));
    assert.ok(html.includes('+2 rep tile'));
    assert.ok(html.includes('🏆'));
});

test('_renderEntry shows discovery badge', () => {
    const html = CombatLogView._renderEntry({
        type: 'discovery', text: 'Discovery found', discovery_effect: 'Orbital placed'
    });
    assert.ok(html.includes('discovery-reward'));
    assert.ok(html.includes('Orbital placed'));
    assert.ok(html.includes('🔍'));
});

test('_renderEntry escapes XSS in text', () => {
    const html = CombatLogView._renderEntry('<script>alert(1)</script>');
    assert.ok(!html.includes('<script>'));
    assert.ok(html.includes('&lt;script&gt;'));
});

test('_renderEntry uses generic icon for unknown type', () => {
    const html = CombatLogView._renderEntry({ type: 'unknown_type', text: 'something' });
    assert.ok(html.includes('▸'));
});

test('_renderCombatBlock includes round number and hex id', () => {
    const block = CombatLogView._renderCombatBlock({
        round_number: 3,
        hex_tile_id: 42,
        log_entries: ['first shot'],
    });
    assert.ok(block.includes('Round 3'));
    assert.ok(block.includes('Sector #42'));
    assert.ok(block.includes('first shot'));
});

test('_renderCombatBlock shows fallback when no entries', () => {
    const block = CombatLogView._renderCombatBlock({ round_number: 1, hex_tile_id: 5, log_entries: [] });
    assert.ok(block.includes('No detail available'));
});

test('renderInto returns early for null element', () => {
    // Should not throw
    CombatLogView.renderInto(null, []);
});

test('renderInto sets innerHTML for empty logs', () => {
    const el = { innerHTML: '' };
    CombatLogView.renderInto(el, []);
    assert.ok(el.innerHTML.includes('No combat this round'));
});

test('renderInto renders combat log list for non-empty logs', () => {
    const el = { innerHTML: '' };
    CombatLogView.renderInto(el, [
        { round_number: 1, hex_tile_id: 10, log_entries: ['A fires at B'] }
    ]);
    assert.ok(el.innerHTML.includes('Combat Log'));
    assert.ok(el.innerHTML.includes('Round 1'));
    assert.ok(el.innerHTML.includes('A fires at B'));
});

test('renderRewardSummary shows empty message when no rewards', () => {
    const el = { innerHTML: '' };
    CombatLogView.renderRewardSummary([
        { hex_tile_id: 1, log_entries: [{ type: 'ship_destroyed', text: 'Boom' }] }
    ], el);
    assert.ok(el.innerHTML.includes('No rewards'));
});

test('renderRewardSummary lists reputation and discovery rewards', () => {
    const el = { innerHTML: '' };
    CombatLogView.renderRewardSummary([
        {
            hex_tile_id: 7,
            log_entries: [
                { type: 'reputation', tiles_awarded: 1 },
                { type: 'discovery', discovery_effect: 'Ancient cruiser gained' },
            ]
        }
    ], el);
    assert.ok(el.innerHTML.includes('+1 reputation tile(s) in sector #7'));
    assert.ok(el.innerHTML.includes('Discovery: Ancient cruiser gained'));
});

// -----------------------------------------------------------------------
// DiplomacyPanel tests
// -----------------------------------------------------------------------

console.log('\n-- DiplomacyPanel --');

test('exports required functions', () => {
    assert.strictEqual(typeof DiplomacyPanel.render, 'function');
    assert.strictEqual(typeof DiplomacyPanel.renderInto, 'function');
    assert.strictEqual(typeof DiplomacyPanel.showProposeDialog, 'function');
    assert.strictEqual(typeof DiplomacyPanel._renderRelation, 'function');
    assert.strictEqual(typeof DiplomacyPanel._statusLabel, 'function');
    assert.strictEqual(typeof DiplomacyPanel._otherPlayerName, 'function');
});

test('_statusLabel returns correct CSS classes', () => {
    assert.ok(DiplomacyPanel._statusLabel('active').includes('active'));
    assert.ok(DiplomacyPanel._statusLabel('pending').includes('pending'));
    assert.ok(DiplomacyPanel._statusLabel('broken').includes('broken'));
});

test('_otherPlayerName returns partner name for player_a', () => {
    const relation = { player_a_id: 1, player_b_id: 2 };
    const nameMap = { 1: 'Alice', 2: 'Bob' };
    const name = DiplomacyPanel._otherPlayerName(relation, 1, nameMap);
    assert.strictEqual(name, 'Bob');
});

test('_otherPlayerName returns partner name for player_b', () => {
    const relation = { player_a_id: 1, player_b_id: 2 };
    const nameMap = { 1: 'Alice', 2: 'Bob' };
    const name = DiplomacyPanel._otherPlayerName(relation, 2, nameMap);
    assert.strictEqual(name, 'Alice');
});

test('_otherPlayerName falls back to "Player #N" for unknown id', () => {
    const relation = { player_a_id: 1, player_b_id: 99 };
    const name = DiplomacyPanel._otherPlayerName(relation, 1, {});
    assert.strictEqual(name, 'Player #99');
});

test('_renderRelation escapes XSS in player names', () => {
    const relation = {
        id: 1, player_a_id: 1, player_b_id: 2, status: 'active',
        proposer_player_id: 1, proposed_at_round: 1, accepted_at_round: 1,
        broken_by_player_id: null, broken_at_round: null, traitor_player_id: null,
    };
    const nameMap = { 1: '<script>alert(1)</script>', 2: 'Safe Name' };
    const html = DiplomacyPanel._renderRelation(relation, 2, nameMap, 10, null, null);
    assert.ok(!html.includes('<script>'));
    assert.ok(html.includes('&lt;script&gt;'));
});

test('_renderRelation shows traitor token when traitor_player_id is set', () => {
    const relation = {
        id: 2, player_a_id: 3, player_b_id: 4, status: 'broken',
        proposer_player_id: 3, proposed_at_round: 2, accepted_at_round: 2,
        broken_by_player_id: 3, broken_at_round: 3, traitor_player_id: 3,
    };
    const nameMap = { 3: 'Eve', 4: 'Mallory' };
    const html = DiplomacyPanel._renderRelation(relation, 4, nameMap, 5, null, null);
    assert.ok(html.includes('Traitor'));
});

test('_renderRelation shows Accept button for non-proposer on pending', () => {
    const relation = {
        id: 3, player_a_id: 10, player_b_id: 20, status: 'pending',
        proposer_player_id: 10, proposed_at_round: 1, accepted_at_round: null,
        broken_by_player_id: null, broken_at_round: null, traitor_player_id: null,
    };
    const nameMap = { 10: 'P1', 20: 'P2' };
    const html = DiplomacyPanel._renderRelation(relation, 20, nameMap, 5,
        () => {}, () => {});
    assert.ok(html.includes('btn-accept'));
    assert.ok(html.includes('Accept'));
});

test('_renderRelation does NOT show Accept button for proposer', () => {
    const relation = {
        id: 4, player_a_id: 10, player_b_id: 20, status: 'pending',
        proposer_player_id: 10, proposed_at_round: 1, accepted_at_round: null,
        broken_by_player_id: null, broken_at_round: null, traitor_player_id: null,
    };
    const nameMap = { 10: 'P1', 20: 'P2' };
    const html = DiplomacyPanel._renderRelation(relation, 10, nameMap, 5,
        () => {}, () => {});
    assert.ok(!html.includes('btn-accept'));
});

test('_renderRelation shows Break button for party on active relation', () => {
    const relation = {
        id: 5, player_a_id: 10, player_b_id: 20, status: 'active',
        proposer_player_id: 10, proposed_at_round: 1, accepted_at_round: 2,
        broken_by_player_id: null, broken_at_round: null, traitor_player_id: null,
    };
    const nameMap = { 10: 'P1', 20: 'P2' };
    const html = DiplomacyPanel._renderRelation(relation, 10, nameMap, 5,
        () => {}, () => {});
    assert.ok(html.includes('btn-break'));
});

test('renderInto returns early for null element', () => {
    // Should not throw
    DiplomacyPanel.renderInto(null, [], 1, {}, 1, {});
});

test('renderInto shows empty panel message for no relations', () => {
    const el = { innerHTML: '', querySelectorAll: () => [] };
    DiplomacyPanel.renderInto(el, [], 1, {}, 1, {});
    assert.ok(el.innerHTML.includes('No diplomatic relations'));
});

test('renderInto groups active, pending, broken relations', () => {
    const el = { innerHTML: '', querySelectorAll: () => [] };
    const relations = [
        {
            id: 1, player_a_id: 1, player_b_id: 2, status: 'active',
            proposer_player_id: 1, proposed_at_round: 1, accepted_at_round: 1,
            broken_by_player_id: null, broken_at_round: null, traitor_player_id: null,
        },
        {
            id: 2, player_a_id: 1, player_b_id: 3, status: 'pending',
            proposer_player_id: 1, proposed_at_round: 2, accepted_at_round: null,
            broken_by_player_id: null, broken_at_round: null, traitor_player_id: null,
        },
    ];
    DiplomacyPanel.renderInto(el, relations, 1, { 1: 'Me', 2: 'Ally', 3: 'Other' }, 10, {});
    assert.ok(el.innerHTML.includes('Active Alliances'));
    assert.ok(el.innerHTML.includes('Pending Proposals'));
});

// -----------------------------------------------------------------------
// Summary
// -----------------------------------------------------------------------

console.log(`\nResults: ${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
