// Eclipse: Second Dawn - Combat Log View
// Renders combat resolution history with round-by-round detail,
// reputation tile awards, and discovery rewards from combat.

const CombatLogView = (() => {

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
    // Entry rendering
    // -----------------------------------------------------------------------

    /**
     * Render a single log entry line.  Entries may be plain strings or objects
     * with a "type" field that allows richer presentation.
     *
     * Known entry types:
     *   "missile_salvo"   – missile firing phase
     *   "cannon_salvo"    – cannon firing phase
     *   "hit"             – a hit was scored
     *   "ship_destroyed"  – a ship was eliminated
     *   "retreat"         – a ship retreated
     *   "reputation"      – reputation tile(s) awarded
     *   "discovery"       – discovery reward from combat
     *   "population_attack" – post-combat population attack
     *   "sector_claimed"  – sector ownership transferred
     *   "repair"          – end-of-combat repair
     */
    function _renderEntry(entry) {
        if (typeof entry === 'string') {
            return '<li class="combat-entry">' + escapeHtml(entry) + '</li>';
        }

        const type   = entry.type || 'generic';
        const text   = entry.text || entry.message || JSON.stringify(entry);
        const cssClass = 'combat-entry entry-' + escapeHtml(type);

        let icon = '';
        switch (type) {
            case 'missile_salvo':    icon = '🚀 '; break;
            case 'cannon_salvo':     icon = '💥 '; break;
            case 'hit':              icon = '☄️ ';  break;
            case 'ship_destroyed':   icon = '💀 '; break;
            case 'retreat':          icon = '↩️ ';  break;
            case 'reputation':       icon = '🏆 '; break;
            case 'discovery':        icon = '🔍 '; break;
            case 'population_attack':icon = '👥 '; break;
            case 'sector_claimed':   icon = '🏳️ '; break;
            case 'repair':           icon = '🔧 '; break;
            default:                 icon = '▸ ';  break;
        }

        // For reputation and discovery entries, show the reward detail prominently
        let extra = '';
        if (type === 'reputation' && entry.tiles_awarded != null) {
            extra = ' <span class="reward-badge reputation-reward">' +
                '+' + entry.tiles_awarded + ' rep tile' + (entry.tiles_awarded !== 1 ? 's' : '') +
                '</span>';
        }
        if (type === 'discovery' && entry.discovery_effect) {
            extra = ' <span class="reward-badge discovery-reward">' +
                escapeHtml(String(entry.discovery_effect)) + '</span>';
        }

        return '<li class="' + cssClass + '">' + icon + escapeHtml(text) + extra + '</li>';
    }

    // -----------------------------------------------------------------------
    // Combat block rendering
    // -----------------------------------------------------------------------

    function _renderCombatBlock(log) {
        const roundNum = log.round_number || '?';
        const hexId    = log.hex_tile_id  || '?';
        const entries  = (log.log_entries || []).map(_renderEntry).join('');

        return '<div class="combat-block">' +
            '<div class="combat-block-header">' +
                '<span class="combat-round-num">Round ' + roundNum + '</span>' +
                '<span class="combat-hex-id">Sector #' + hexId + '</span>' +
            '</div>' +
            '<ul class="combat-entries">' + (entries || '<li class="combat-entry">No detail available</li>') + '</ul>' +
            '</div>';
    }

    // -----------------------------------------------------------------------
    // Main render
    // -----------------------------------------------------------------------

    /**
     * Render combat logs into the #combat-log element.
     * Also used by CombatLogView.renderInto() for custom containers.
     *
     * @param {Object[]} logs - Array of combat log objects from GET /games/{id}/combat/logs
     */
    function render(logs) {
        const el = document.getElementById('combat-log');
        if (el) renderInto(el, logs);
    }

    function renderInto(el, logs) {
        if (!el) return;

        if (!logs || logs.length === 0) {
            el.innerHTML = '<h3>Combat Log</h3><p class="panel-empty">No combat this round</p>';
            return;
        }

        const blocks = logs.map(_renderCombatBlock).join('');
        el.innerHTML = '<h3>Combat Log</h3><div class="combat-log-list">' + blocks + '</div>';
    }

    // -----------------------------------------------------------------------
    // Post-combat reward summary
    // -----------------------------------------------------------------------

    /**
     * Render a compact reward summary (reputation tiles + discovery rewards)
     * into a target element.  Useful for showing the outcome of a just-resolved battle.
     *
     * @param {Object[]} logs
     * @param {HTMLElement} targetEl
     */
    function renderRewardSummary(logs, targetEl) {
        if (!targetEl || !logs) return;

        const rewards = [];
        for (const log of logs) {
            for (const entry of (log.log_entries || [])) {
                if (typeof entry === 'object') {
                    if (entry.type === 'reputation' && entry.tiles_awarded) {
                        rewards.push('+' + entry.tiles_awarded + ' reputation tile(s) in sector #' + log.hex_tile_id);
                    }
                    if (entry.type === 'discovery' && entry.discovery_effect) {
                        rewards.push('Discovery: ' + entry.discovery_effect);
                    }
                }
            }
        }

        if (rewards.length === 0) {
            targetEl.innerHTML = '<p class="panel-empty">No rewards this combat phase</p>';
            return;
        }

        targetEl.innerHTML =
            '<ul class="reward-list">' +
            rewards.map(function (r) {
                return '<li class="reward-item">' + escapeHtml(r) + '</li>';
            }).join('') +
            '</ul>';
    }

    // -----------------------------------------------------------------------
    // Public API
    // -----------------------------------------------------------------------
    return {
        render,
        renderInto,
        renderRewardSummary,
        _renderEntry,
        _renderCombatBlock,
    };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = CombatLogView;
}
