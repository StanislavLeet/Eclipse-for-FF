// Eclipse: Second Dawn - Diplomacy Panel
// Renders the diplomatic relations panel: ambassador exchange state, pending proposals,
// break-diplomacy actions, and traitor-token visibility.

const DiplomacyPanel = (() => {

    // -----------------------------------------------------------------------
    // Utility
    // -----------------------------------------------------------------------
    function escapeHtml(str) {
        if (typeof str !== 'string') str = String(str);
        return str
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    // -----------------------------------------------------------------------
    // Status label helpers
    // -----------------------------------------------------------------------

    function _statusLabel(status) {
        switch (status) {
            case 'pending':  return '<span class="diplo-status pending">Pending</span>';
            case 'active':   return '<span class="diplo-status active">Active</span>';
            case 'broken':   return '<span class="diplo-status broken">Broken</span>';
            default:         return '<span class="diplo-status">' + escapeHtml(status) + '</span>';
        }
    }

    /**
     * Derive the display name for the "other" player in a relation, given the
     * current player's ID and a player-list lookup map.
     */
    function _otherPlayerName(relation, myPlayerId, playerNameMap) {
        const otherId = relation.player_a_id === myPlayerId
            ? relation.player_b_id
            : relation.player_a_id;
        return playerNameMap[otherId] || ('Player #' + otherId);
    }

    // -----------------------------------------------------------------------
    // Single relation row
    // -----------------------------------------------------------------------

    /**
     * Render one diplomatic relation as an HTML fragment.
     *
     * @param {Object}   relation      - RelationOut from the API
     * @param {number}   myPlayerId    - The current user's player ID in this game
     * @param {Object}   playerNameMap - { [player_id]: displayName }
     * @param {number}   gameId        - For wiring action buttons
     * @param {Function} onBreak       - Callback: (gameId, relationId) when break is clicked
     * @param {Function} onAccept      - Callback: (gameId, relationId) when accept is clicked
     */
    function _renderRelation(relation, myPlayerId, playerNameMap, gameId, onBreak, onAccept) {
        const otherName = escapeHtml(_otherPlayerName(relation, myPlayerId, playerNameMap));
        const statusHtml = _statusLabel(relation.status);

        // Traitor token: shown when a player broke an active relation
        const traitorHtml = relation.traitor_player_id != null
            ? '<span class="traitor-token" title="Traitor token held">&#9760; Traitor</span>'
            : '';

        // Proposer label (who proposed)
        const proposerName = playerNameMap[relation.proposer_player_id]
            || ('Player #' + relation.proposer_player_id);
        const proposerHtml = '<span class="diplo-proposer">Proposed by: ' +
            escapeHtml(proposerName) + '</span>';

        // Action buttons
        let actionsHtml = '';
        const iAmProposer = relation.proposer_player_id === myPlayerId;
        const iAmParty = relation.player_a_id === myPlayerId || relation.player_b_id === myPlayerId;

        if (iAmParty && relation.status === 'pending' && !iAmProposer) {
            // Only the non-proposer can accept
            actionsHtml += '<button class="btn-diplo btn-accept" ' +
                'data-game-id="' + gameId + '" ' +
                'data-relation-id="' + relation.id + '">Accept</button> ';
        }
        if (iAmParty && (relation.status === 'pending' || relation.status === 'active')) {
            actionsHtml += '<button class="btn-diplo btn-break" ' +
                'data-game-id="' + gameId + '" ' +
                'data-relation-id="' + relation.id + '">Break</button>';
        }

        return '<div class="diplo-relation diplo-' + escapeHtml(relation.status) + '">' +
            '<div class="diplo-relation-header">' +
                '<span class="diplo-partner">' + otherName + '</span>' +
                statusHtml +
                traitorHtml +
            '</div>' +
            '<div class="diplo-relation-meta">' +
                proposerHtml +
                (relation.accepted_at_round != null
                    ? ' <span class="diplo-round">Accepted R' + relation.accepted_at_round + '</span>'
                    : '') +
                (relation.broken_at_round != null
                    ? ' <span class="diplo-round">Broken R' + relation.broken_at_round + '</span>'
                    : '') +
            '</div>' +
            (actionsHtml ? '<div class="diplo-actions">' + actionsHtml + '</div>' : '') +
        '</div>';
    }

    // -----------------------------------------------------------------------
    // Main render
    // -----------------------------------------------------------------------

    /**
     * Render the diplomacy panel into #diplomacy-panel.
     *
     * @param {Object[]} relations    - Array of RelationOut from GET /games/{id}/diplomacy
     * @param {number}   myPlayerId  - Current player's ID in this game
     * @param {Object}   playerNameMap - { [player_id]: displayName }
     * @param {number}   gameId
     * @param {Object}   callbacks   - { onBreak(gameId, relId), onAccept(gameId, relId), onPropose(gameId) }
     */
    function render(relations, myPlayerId, playerNameMap, gameId, callbacks) {
        const el = document.getElementById('diplomacy-panel');
        if (el) renderInto(el, relations, myPlayerId, playerNameMap, gameId, callbacks);
    }

    function renderInto(el, relations, myPlayerId, playerNameMap, gameId, callbacks) {
        if (!el) return;
        callbacks = callbacks || {};

        const active  = (relations || []).filter(r => r.status === 'active');
        const pending = (relations || []).filter(r => r.status === 'pending');
        const broken  = (relations || []).filter(r => r.status === 'broken');

        const renderGroup = (list, label) => {
            if (list.length === 0) return '';
            const rows = list.map(r =>
                _renderRelation(r, myPlayerId, playerNameMap, gameId,
                    callbacks.onBreak, callbacks.onAccept)
            ).join('');
            return '<div class="diplo-group"><h4 class="diplo-group-label">' +
                escapeHtml(label) + '</h4>' + rows + '</div>';
        };

        const proposeBtn = typeof callbacks.onPropose === 'function'
            ? '<button id="diplo-propose-btn" class="btn-diplo btn-propose">+ Propose Diplomacy</button>'
            : '';

        let html = '<h3>Diplomacy</h3>';
        if (proposeBtn) html += '<div class="diplo-top-action">' + proposeBtn + '</div>';

        if (active.length === 0 && pending.length === 0 && broken.length === 0) {
            html += '<p class="panel-empty">No diplomatic relations this game</p>';
        } else {
            html += renderGroup(active, 'Active Alliances');
            html += renderGroup(pending, 'Pending Proposals');
            html += renderGroup(broken, 'Broken (history)');
        }

        el.innerHTML = html;

        // Wire up buttons
        el.querySelectorAll('.btn-accept').forEach(btn => {
            btn.addEventListener('click', function () {
                if (typeof callbacks.onAccept === 'function') {
                    callbacks.onAccept(
                        parseInt(btn.dataset.gameId, 10),
                        parseInt(btn.dataset.relationId, 10)
                    );
                }
            });
        });

        el.querySelectorAll('.btn-break').forEach(btn => {
            btn.addEventListener('click', function () {
                if (typeof callbacks.onBreak === 'function') {
                    callbacks.onBreak(
                        parseInt(btn.dataset.gameId, 10),
                        parseInt(btn.dataset.relationId, 10)
                    );
                }
            });
        });

        const proposeEl = el.querySelector('#diplo-propose-btn');
        if (proposeEl && typeof callbacks.onPropose === 'function') {
            proposeEl.addEventListener('click', function () {
                callbacks.onPropose(gameId);
            });
        }
    }

    // -----------------------------------------------------------------------
    // Propose dialog (minimal inline form)
    // -----------------------------------------------------------------------

    /**
     * Show a simple dialog for proposing diplomacy to another player.
     * Returns a Promise that resolves to { targetPlayerId, roundNumber } or null (cancelled).
     *
     * @param {Object} playerNameMap - { [player_id]: displayName }
     * @param {number} myPlayerId    - Current player (excluded from target list)
     */
    function showProposeDialog(playerNameMap, myPlayerId) {
        return new Promise(resolve => {
            const options = Object.entries(playerNameMap)
                .filter(([id]) => parseInt(id, 10) !== myPlayerId)
                .map(([id, name]) =>
                    '<option value="' + escapeHtml(id) + '">' + escapeHtml(name) + '</option>'
                ).join('');

            if (!options) {
                alert('No other players to propose diplomacy with.');
                resolve(null);
                return;
            }

            const roundVal = prompt(
                'Propose Diplomacy\n\nSelect target player ID and round number.\n\n' +
                'Available players:\n' +
                Object.entries(playerNameMap)
                    .filter(([id]) => parseInt(id, 10) !== myPlayerId)
                    .map(([id, name]) => '  ' + id + ': ' + name)
                    .join('\n') +
                '\n\nEnter target player ID:'
            );
            if (roundVal === null) { resolve(null); return; }
            const targetId = parseInt(roundVal, 10);
            if (!targetId || !playerNameMap[targetId]) {
                alert('Invalid player ID.');
                resolve(null);
                return;
            }
            resolve({ targetPlayerId: targetId, roundNumber: 1 });
        });
    }

    // -----------------------------------------------------------------------
    // Public API
    // -----------------------------------------------------------------------
    return {
        render,
        renderInto,
        showProposeDialog,
        // Exposed for testing
        _renderRelation,
        _statusLabel,
        _otherPlayerName,
    };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = DiplomacyPanel;
}
