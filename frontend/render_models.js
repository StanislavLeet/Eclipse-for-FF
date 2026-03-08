// Eclipse: Second Dawn - Render Models
// Data normalisation and entity-type constants for board rendering.
// This module bridges the raw API response shape and the rendering layer.
// All rendering decisions that depend on game semantics belong here, not in
// hex_renderer.js or board.js, so that the visual contract can be verified
// and updated independently of low-level SVG code.

const RenderModels = (() => {

    // -----------------------------------------------------------------------
    // Entity type constants
    // -----------------------------------------------------------------------

    // Distinguishes the visual identity of every object that can appear on a
    // hex tile.  Renderer functions receive one of these strings to pick the
    // correct symbol, color, and tooltip.
    const ENTITY_TYPE = {
        // Player-owned combat ships
        INTERCEPTOR:  'interceptor',
        CRUISER:      'cruiser',
        DREADNOUGHT:  'dreadnought',
        STARBASE:     'starbase',

        // Player-built structures (non-combat)
        ORBITAL:      'orbital',
        MONOLITH:     'monolith',

        // NPC entities
        ANCIENT:      'ancient',
        GUARDIAN:     'guardian',
        GCDS:         'gcds',
    };

    // NPC types that can appear in the npc_type field of a ship record.
    const NPC_TYPES = new Set(['ancient', 'guardian', 'gcds']);

    // Influence disc indicator is rendered separately from ship presence to
    // make sector control unambiguous.  Ownership is communicated through the
    // tile background tint AND a small coloured pip at the hex center.
    // Ships use triangle icons placed in the upper portion of the hex.

    // -----------------------------------------------------------------------
    // Tile model normalisation
    // -----------------------------------------------------------------------

    /**
     * Normalise a raw API tile object into a render-ready representation.
     * Adds computed fields and splits ship list into player ships and NPC
     * entities so the renderer can treat them independently.
     *
     * @param {Object} tile - Raw tile from GET /games/{id}/map
     * @param {Object} playerIndexMap - player_id -> color index (0-based)
     * @returns {Object} Normalised tile ready for renderTile()
     */
    function normaliseTile(tile, playerIndexMap) {
        const playerShips = [];
        const npcEntities = [];

        for (const ship of (tile.ships || [])) {
            if (ship.npc_type && NPC_TYPES.has(ship.npc_type)) {
                npcEntities.push({
                    id:       ship.id,
                    type:     ship.npc_type,  // "ancient" | "guardian" | "gcds"
                    hp:       ship.hp_remaining,
                });
            } else {
                playerShips.push({
                    id:        ship.id,
                    shipType:  ship.ship_type,
                    playerId:  ship.player_id,
                    colorIdx:  playerIndexMap[ship.player_id] ?? 0,
                    hp:        ship.hp_remaining,
                });
            }
        }

        const orbitals  = (tile.structures || []).filter(s => s.structure_type === 'orbital');
        const monoliths = (tile.structures || []).filter(s => s.structure_type === 'monolith');

        return {
            id:                  tile.id,
            q:                   tile.q,
            r:                   tile.r,
            tileType:            tile.tile_type,
            tileTemplateId:      tile.tile_template_id,
            rotation:            tile.rotation || 0,
            isExplored:          tile.is_explored,
            ownerPlayerId:       tile.owner_player_id,
            ownerColorIdx:       tile.owner_player_id != null
                                     ? (playerIndexMap[tile.owner_player_id] ?? 0)
                                     : null,
            printedVp:           tile.printed_vp || 0,
            hasDiscoveryToken:   tile.has_discovery_token || false,
            system:              tile.system || null,
            playerShips,
            npcEntities,
            orbitals:            orbitals.map(s => ({
                                     id:          s.id,
                                     ownerId:     s.owner_player_id,
                                     colorIdx:    playerIndexMap[s.owner_player_id] ?? 0,
                                 })),
            monoliths:           monoliths.map(s => ({
                                     id:          s.id,
                                     ownerId:     s.owner_player_id,
                                     colorIdx:    playerIndexMap[s.owner_player_id] ?? 0,
                                 })),
        };
    }

    // -----------------------------------------------------------------------
    // Visibility rules (hidden vs public information)
    // -----------------------------------------------------------------------

    /**
     * Return true if the tile's sector identity (template ID, printed VP) is
     * public information.  In this implementation all explored tiles are
     * public; unexplored tiles only show the back face.
     */
    function isTileInfoPublic(tile) {
        return tile.isExplored;
    }

    /**
     * Return true if the discovery token on this tile is visible.
     * Discovery tokens on unexplored tiles are face-down (the token exists
     * but its content is hidden from all players until exploration).
     */
    function isDiscoveryTokenVisible(tile) {
        // Token presence is known (it's marked on the unexplored hex face)
        // but token content is revealed only after exploration resolves.
        return tile.hasDiscoveryToken;
    }

    /**
     * Return true if NPC defenders in this sector are public information.
     * Ancient ships on an unexplored tile: hidden until the tile is explored.
     * Ancients on an explored tile: visible to all.
     */
    function areNPCsVisible(tile) {
        return tile.isExplored;
    }

    // -----------------------------------------------------------------------
    // Entity colour lookup
    // -----------------------------------------------------------------------

    const NPC_COLORS = {
        ancient:  '#888888',
        guardian: '#00cccc',
        gcds:     '#ff3333',
    };

    const STRUCTURE_COLORS = {
        orbital:  '#88ffcc',
        monolith: '#cc88ff',
    };

    function npcColor(npcType) {
        return NPC_COLORS[npcType] || '#aaaaaa';
    }

    function structureColor(structureType) {
        return STRUCTURE_COLORS[structureType] || '#ffffff';
    }

    // -----------------------------------------------------------------------
    // Public API
    // -----------------------------------------------------------------------
    return {
        ENTITY_TYPE,
        NPC_TYPES,
        NPC_COLORS,
        STRUCTURE_COLORS,
        normaliseTile,
        isTileInfoPublic,
        isDiscoveryTokenVisible,
        areNPCsVisible,
        npcColor,
        structureColor,
    };
})();

// Export for Node.js test environments
if (typeof module !== 'undefined' && module.exports) {
    module.exports = RenderModels;
}
