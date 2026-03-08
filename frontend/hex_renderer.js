// Eclipse: Second Dawn - Hex Renderer
// Handles axial-coordinate math and SVG rendering for the game board.
// Uses flat-top hexagons.

const HexRenderer = (() => {
    // ---------------------------------------------------------------------------
    // Coordinate math (flat-top hexagons)
    // ---------------------------------------------------------------------------

    // Convert axial (q, r) to pixel (x, y) for a flat-top hex of given size.
    // Origin is at (0, 0).
    function axialToPixel(q, r, size) {
        const x = size * (3 / 2) * q;
        const y = size * (Math.sqrt(3) / 2 * q + Math.sqrt(3) * r);
        return { x, y };
    }

    // Convert pixel (x, y) back to fractional axial coordinates.
    function pixelToAxial(x, y, size) {
        const q = (2 / 3) * x / size;
        const r = (-1 / 3) * x / size + (Math.sqrt(3) / 3) * y / size;
        return { q, r };
    }

    // Round fractional axial to nearest hex.
    function axialRound(q, r) {
        const s = -q - r;
        let rq = Math.round(q);
        let rr = Math.round(r);
        let rs = Math.round(s);
        const dq = Math.abs(rq - q);
        const dr = Math.abs(rr - r);
        const ds = Math.abs(rs - s);
        if (dq > dr && dq > ds) {
            rq = -rr - rs;
        } else if (dr > ds) {
            rr = -rq - rs;
        }
        return { q: rq, r: rr };
    }

    // Returns the 6 corner pixel positions of a flat-top hex centered at (cx, cy).
    function hexCorners(cx, cy, size) {
        const corners = [];
        for (let i = 0; i < 6; i++) {
            const angleDeg = 60 * i; // flat-top: 0, 60, 120, …
            const angleRad = (Math.PI / 180) * angleDeg;
            corners.push({
                x: cx + size * Math.cos(angleRad),
                y: cy + size * Math.sin(angleRad),
            });
        }
        return corners;
    }

    // Build an SVG polygon points string from corners.
    function cornersToPoints(corners) {
        return corners.map(c => `${c.x.toFixed(2)},${c.y.toFixed(2)}`).join(' ');
    }

    // ---------------------------------------------------------------------------
    // Player colors
    // ---------------------------------------------------------------------------
    const PLAYER_COLORS = [
        '#4488ff', // blue
        '#ff4444', // red
        '#44cc44', // green
        '#ffcc44', // yellow
        '#cc44ff', // purple
        '#ff8844', // orange
    ];

    function playerColor(index) {
        return PLAYER_COLORS[index % PLAYER_COLORS.length];
    }

    // ---------------------------------------------------------------------------
    // SVG helpers
    // ---------------------------------------------------------------------------
    const SVG_NS = 'http://www.w3.org/2000/svg';

    function svgEl(tag, attrs = {}) {
        const el = document.createElementNS(SVG_NS, tag);
        for (const [k, v] of Object.entries(attrs)) {
            el.setAttribute(k, v);
        }
        return el;
    }

    // ---------------------------------------------------------------------------
    // Tile rendering
    // ---------------------------------------------------------------------------

    // Map tile_type string to display label.
    const TILE_TYPE_LABELS = {
        homeworld:       'HOME',
        starting_sector: 'HOME',
        inner:           '',
        middle:          '',
        outer:           '',
        galactic_center: 'GC',
    };

    // Planet type color codes.
    const PLANET_COLORS = {
        money:     '#ffdd44',
        science:   '#44ddff',
        materials: '#ff8844',
        advanced:  '#aa66ff',
        orbital:   '#88ffcc',
    };

    /**
     * Render a single hex tile as an SVG <g> group element.
     *
     * Accepts either a raw API tile object or a normalised tile produced by
     * RenderModels.normaliseTile().  When a normalised tile is supplied,
     * entity rendering uses the pre-split player/NPC ship lists and structure
     * lists.  When a raw tile is supplied, the renderer falls back to the
     * legacy ship list.
     *
     * @param {Object} tile   - Tile data (raw or normalised)
     * @param {number} cx     - Center x in SVG coords
     * @param {number} cy     - Center y in SVG coords
     * @param {number} size   - Hex size (circumradius)
     * @param {Object} opts   - { playerIndexMap, highlighted, selected }
     */
    function renderTile(tile, cx, cy, size, opts = {}) {
        const { playerIndexMap = {}, highlighted = false, selected = false } = opts;

        // Normalise field names - support both raw API and pre-normalised tiles
        const isExplored     = tile.isExplored     ?? tile.is_explored;
        const ownerPlayerId  = tile.ownerPlayerId   ?? tile.owner_player_id;
        const rotation       = tile.rotation || 0;
        const printedVp      = tile.printedVp       ?? tile.printed_vp      ?? 0;
        const hasDiscovery   = tile.hasDiscoveryToken ?? tile.has_discovery_token ?? false;
        const system         = tile.system || null;
        const tileType       = tile.tileType        ?? tile.tile_type;

        const corners = hexCorners(cx, cy, size);
        const points = cornersToPoints(corners);

        const g = svgEl('g', {
            class: 'hex-tile',
            'data-q': tile.q,
            'data-r': tile.r,
            'data-tile-id': tile.id,
        });

        // Background polygon — owner tint when controlled
        let fillColor = '#1a1a35';
        if (!isExplored) {
            fillColor = '#0e0e22';
        } else if (ownerPlayerId != null) {
            const idx = playerIndexMap[ownerPlayerId] ?? 0;
            fillColor = playerColor(idx) + '33'; // 20% opacity tint
        }

        let strokeColor = '#334466';
        if (highlighted) strokeColor = '#ffcc44';
        if (selected) strokeColor = '#44ffcc';

        const hex = svgEl('polygon', {
            points,
            fill: fillColor,
            stroke: strokeColor,
            'stroke-width': highlighted || selected ? 2 : 1,
            class: 'hex-bg',
        });
        g.appendChild(hex);

        if (!isExplored) {
            // Face-down tile
            const label = svgEl('text', {
                x: cx,
                y: cy,
                'text-anchor': 'middle',
                'dominant-baseline': 'central',
                fill: '#334466',
                'font-size': size * 0.25,
                class: 'hex-label',
            });
            label.textContent = '?';
            g.appendChild(label);

            // Discovery token indicator on unexplored tiles
            if (hasDiscovery) {
                renderDiscoveryToken(g, cx, cy - size * 0.5, size);
            }

            return g;
        }

        // Explored tile — tile type label
        const typeLabel = TILE_TYPE_LABELS[tileType] ?? '';
        if (typeLabel) {
            const typeText = svgEl('text', {
                x: cx,
                y: cy - size * 0.55,
                'text-anchor': 'middle',
                fill: '#aaaacc',
                'font-size': size * 0.2,
                class: 'hex-type-label',
            });
            typeText.textContent = typeLabel;
            g.appendChild(typeText);
        }

        // Wormhole facing indicators — drawn first (behind planets)
        if (system && system.wormholes) {
            renderWormholes(g, system.wormholes, cx, cy, size, rotation);
        }

        // Planet slots
        if (system && system.planets) {
            renderPlanets(g, system.planets, cx, cy, size);
        }

        // Printed VP label (top-right corner of hex)
        if (printedVp > 0) {
            renderPrintedVP(g, printedVp, cx, cy, size);
        }

        // Influence disc — separate from ship presence so ownership is unambiguous
        if (ownerPlayerId != null) {
            renderInfluenceDisc(g, playerIndexMap[ownerPlayerId] ?? 0, cx, cy, size);
        }

        // NPC entities (Ancients, Guardians, GCDS)
        const npcEntities = tile.npcEntities || _extractNPCEntities(tile.ships || []);
        if (npcEntities.length > 0) {
            renderNPCEntities(g, npcEntities, cx, cy, size);
        }

        // Player ships
        const playerShips = tile.playerShips || _extractPlayerShips(tile.ships || [], playerIndexMap);
        if (playerShips.length > 0) {
            renderPlayerShips(g, playerShips, cx, cy, size, playerIndexMap);
        }

        // Structures: Orbitals and Monoliths
        const orbitals  = tile.orbitals  || [];
        const monoliths = tile.monoliths || [];
        if (orbitals.length > 0) {
            renderOrbitals(g, orbitals, cx, cy, size);
        }
        if (monoliths.length > 0) {
            renderMonoliths(g, monoliths, cx, cy, size);
        }

        return g;
    }

    // Legacy ship-list splitters — used when a raw (non-normalised) tile is passed.
    function _extractNPCEntities(ships) {
        return ships
            .filter(s => s.npc_type)
            .map(s => ({ id: s.id, type: s.npc_type, hp: s.hp_remaining }));
    }

    function _extractPlayerShips(ships, playerIndexMap) {
        return ships
            .filter(s => !s.npc_type)
            .map(s => ({
                id:       s.id,
                shipType: s.ship_type,
                playerId: s.player_id,
                colorIdx: playerIndexMap[s.player_id] ?? 0,
                hp:       s.hp_remaining,
            }));
    }

    /**
     * Render planet circles for a hex tile.
     * Planets are placed in a small arc below center.
     */
    function renderPlanets(g, planets, cx, cy, size) {
        const count = planets.length;
        if (count === 0) return;

        const spacing = size * 0.3;
        const startX = cx - ((count - 1) * spacing) / 2;
        const baseY = cy + size * 0.25;

        for (let i = 0; i < count; i++) {
            const planet = planets[i];
            const px = startX + i * spacing;
            const color = PLANET_COLORS[planet.type] ?? '#aaaaaa';

            g.appendChild(svgEl('circle', {
                cx: px,
                cy: baseY,
                r: size * 0.1,
                fill: color,
                stroke: '#ffffff',
                'stroke-width': 0.5,
                class: 'hex-planet',
                'data-planet-type': planet.type,
            }));

            // Population cube overlay (if colonized)
            if (planet.owner_player_id != null) {
                // Small square marker
                const sq = size * 0.08;
                g.appendChild(svgEl('rect', {
                    x: px - sq,
                    y: baseY - sq,
                    width: sq * 2,
                    height: sq * 2,
                    fill: '#ffffff',
                    opacity: 0.9,
                    class: 'hex-pop-cube',
                }));
            }
        }
    }

    /**
     * Render wormhole direction indicators as small triangles on hex edges.
     * wormholes is an array of integers 0-5 indicating which edge has a wormhole.
     * Edges are numbered 0-5 starting from the right and going clockwise for flat-top.
     * rotation shifts the edge indices.
     */
    function renderWormholes(g, wormholes, cx, cy, size, rotation) {
        for (const edge of wormholes) {
            const rotatedEdge = (edge + rotation) % 6;
            const angleDeg = 60 * rotatedEdge;
            const angleRad = (Math.PI / 180) * angleDeg;
            const dist = size * 0.8;
            const wx = cx + dist * Math.cos(angleRad);
            const wy = cy + dist * Math.sin(angleRad);

            g.appendChild(svgEl('circle', {
                cx: wx,
                cy: wy,
                r: size * 0.07,
                fill: '#88aaff',
                opacity: 0.85,
                class: 'hex-wormhole',
            }));
        }
    }

    /**
     * Render an influence disc indicator in the center of a hex.
     * Drawn as a small filled ring so it is visually distinct from ships.
     *
     * @param {SVGGElement} g         - Parent group
     * @param {number}      colorIdx  - Player color index
     * @param {number}      cx, cy    - Center coords
     * @param {number}      size      - Hex circumradius
     */
    function renderInfluenceDisc(g, colorIdx, cx, cy, size) {
        // Outer filled circle
        g.appendChild(svgEl('circle', {
            cx,
            cy,
            r: size * 0.13,
            fill: playerColor(colorIdx),
            opacity: 0.85,
            class: 'hex-influence-disc',
        }));
        // Inner cutout to make it look like a disc/ring
        g.appendChild(svgEl('circle', {
            cx,
            cy,
            r: size * 0.07,
            fill: '#1a1a35',
            opacity: 0.9,
            class: 'hex-influence-hole',
        }));
    }

    /**
     * Render a discovery token indicator (small diamond).
     * Shown on unexplored tiles that have a discovery token waiting.
     */
    function renderDiscoveryToken(g, x, y, size) {
        const r = size * 0.1;
        const pts = `${x},${y - r} ${x + r},${y} ${x},${y + r} ${x - r},${y}`;
        g.appendChild(svgEl('polygon', {
            points: pts,
            fill: '#ffee88',
            stroke: '#ccaa00',
            'stroke-width': 0.8,
            class: 'hex-discovery-token',
        }));
    }

    /**
     * Render the printed VP value for an explored sector in the top-right area.
     */
    function renderPrintedVP(g, vp, cx, cy, size) {
        const x = cx + size * 0.52;
        const y = cy - size * 0.45;
        g.appendChild(svgEl('text', {
            x,
            y,
            'text-anchor': 'middle',
            'dominant-baseline': 'central',
            fill: '#ffffaa',
            'font-size': size * 0.22,
            'font-weight': 'bold',
            class: 'hex-printed-vp',
        })).textContent = vp;
    }

    /**
     * Render NPC entities (Ancients, Guardians, GCDS) as distinct shapes.
     * Ancients: grey diamond
     * Guardians: cyan pentagon (simplified as circle)
     * GCDS: red star (simplified as large diamond)
     *
     * @param {SVGGElement} g          - Parent group
     * @param {Object[]}    entities   - [{id, type, hp}]
     * @param {number}      cx, cy
     * @param {number}      size
     */
    function renderNPCEntities(g, entities, cx, cy, size) {
        const NPC_COLORS = { ancient: '#888888', guardian: '#00cccc', gcds: '#ff3333' };
        const byType = {};
        for (const e of entities) {
            if (!byType[e.type]) byType[e.type] = [];
            byType[e.type].push(e);
        }

        const types = Object.keys(byType);
        const offset = size * 0.28;
        const startX = cx - ((types.length - 1) * offset) / 2;
        const sy = cy + size * 0.35;

        types.forEach((type, i) => {
            const group = byType[type];
            const ex = startX + i * offset;
            const color = NPC_COLORS[type] || '#aaaaaa';
            const r = size * 0.09;

            if (type === 'gcds') {
                // Large diamond for GCDS
                const pts = `${ex},${sy - r * 1.4} ${ex + r * 1.4},${sy} ${ex},${sy + r * 1.4} ${ex - r * 1.4},${sy}`;
                g.appendChild(svgEl('polygon', {
                    points: pts,
                    fill: color,
                    stroke: '#ffffff',
                    'stroke-width': 0.8,
                    class: 'hex-npc hex-gcds',
                    'data-npc-type': type,
                    'data-count': group.length,
                }));
            } else {
                // Circle for Ancients and Guardians
                g.appendChild(svgEl('circle', {
                    cx: ex,
                    cy: sy,
                    r,
                    fill: color,
                    stroke: '#ffffff',
                    'stroke-width': 0.8,
                    class: `hex-npc hex-${type}`,
                    'data-npc-type': type,
                    'data-count': group.length,
                }));
            }

            if (group.length > 1) {
                g.appendChild(svgEl('text', {
                    x: ex + r,
                    y: sy - r,
                    fill: '#ffffff',
                    'font-size': size * 0.17,
                    'text-anchor': 'middle',
                    class: 'hex-npc-count',
                })).textContent = group.length;
            }
        });
    }

    /**
     * Render player ships as triangles grouped by player.
     * Each player's ships are shown as a single triangle with a count badge.
     *
     * @param {SVGGElement} g          - Parent group
     * @param {Object[]}    ships      - [{id, shipType, playerId, colorIdx, hp}]
     * @param {number}      cx, cy
     * @param {number}      size
     * @param {Object}      playerIndexMap
     */
    function renderPlayerShips(g, ships, cx, cy, size, playerIndexMap) {
        // Group by player
        const byPlayer = {};
        for (const ship of ships) {
            const pid = ship.playerId ?? ship.player_id ?? 'unknown';
            if (!byPlayer[pid]) byPlayer[pid] = [];
            byPlayer[pid].push(ship);
        }

        const playerIds = Object.keys(byPlayer);
        const offset = size * 0.3;
        const startX = cx - ((playerIds.length - 1) * offset) / 2;
        const sy = cy - size * 0.3;

        playerIds.forEach((pid, i) => {
            const shipList = byPlayer[pid];
            const sx = startX + i * offset;
            const colorIdx = shipList[0].colorIdx
                ?? (playerIndexMap ? (playerIndexMap[parseInt(pid)] ?? i) : i);
            const color = playerColor(colorIdx);

            const half = size * 0.1;
            const pts = `${sx},${sy - half} ${sx - half},${sy + half} ${sx + half},${sy + half}`;
            g.appendChild(svgEl('polygon', {
                points: pts,
                fill: color,
                stroke: '#ffffff',
                'stroke-width': 0.5,
                class: 'hex-ship',
                'data-ship-count': shipList.length,
                'data-player-id': pid,
            }));

            if (shipList.length > 1) {
                g.appendChild(svgEl('text', {
                    x: sx + half,
                    y: sy - half,
                    fill: '#ffffff',
                    'font-size': size * 0.18,
                    'text-anchor': 'middle',
                    class: 'hex-ship-count',
                })).textContent = shipList.length;
            }
        });
    }

    /**
     * Render Orbital markers — small rings in the lower-left area.
     * One ring per orbital, coloured by owning player.
     */
    function renderOrbitals(g, orbitals, cx, cy, size) {
        orbitals.forEach((orb, i) => {
            const ox = cx - size * 0.45 + i * size * 0.22;
            const oy = cy + size * 0.5;
            const r = size * 0.08;
            // Outer ring
            g.appendChild(svgEl('circle', {
                cx: ox, cy: oy, r,
                fill: 'none',
                stroke: playerColor(orb.colorIdx ?? 0),
                'stroke-width': 2,
                class: 'hex-orbital',
                'data-orbital-id': orb.id,
            }));
        });
    }

    /**
     * Render Monolith markers — small filled squares in the lower-right area.
     */
    function renderMonoliths(g, monoliths, cx, cy, size) {
        monoliths.forEach((mon, i) => {
            const mx = cx + size * 0.3 + i * size * 0.22;
            const my = cy + size * 0.45;
            const hw = size * 0.09;
            g.appendChild(svgEl('rect', {
                x: mx - hw, y: my - hw,
                width: hw * 2, height: hw * 2,
                fill: playerColor(mon.colorIdx ?? 0),
                stroke: '#ffffff',
                'stroke-width': 0.8,
                class: 'hex-monolith',
                'data-monolith-id': mon.id,
            }));
        });
    }

    /**
     * Legacy renderShips - kept for API compatibility.
     * Splits raw ship list into NPCs and player ships and delegates.
     */
    function renderShips(g, ships, cx, cy, size, playerIndexMap) {
        const npcs = ships.filter(s => s.npc_type || s.is_ancient);
        const playerShips = ships.filter(s => !s.npc_type && !s.is_ancient);

        if (npcs.length > 0) {
            const entities = npcs.map(s => ({
                id: s.id,
                type: s.npc_type || 'ancient',
                hp: s.hp_remaining,
            }));
            renderNPCEntities(g, entities, cx, cy, size);
        }

        if (playerShips.length > 0) {
            const ships2 = playerShips.map(s => ({
                id: s.id,
                shipType: s.ship_type,
                playerId: s.player_id,
                colorIdx: playerIndexMap[s.player_id] ?? 0,
                hp: s.hp_remaining,
            }));
            renderPlayerShips(g, ships2, cx, cy, size, playerIndexMap);
        }
    }

    // ---------------------------------------------------------------------------
    // Public API
    // ---------------------------------------------------------------------------
    return {
        axialToPixel,
        pixelToAxial,
        axialRound,
        hexCorners,
        cornersToPoints,
        playerColor,
        renderTile,
        renderPlanets,
        renderWormholes,
        renderShips,
        renderInfluenceDisc,
        renderDiscoveryToken,
        renderPrintedVP,
        renderNPCEntities,
        renderPlayerShips,
        renderOrbitals,
        renderMonoliths,
        PLAYER_COLORS,
        PLANET_COLORS,
    };
})();

// Export for Node.js test environments
if (typeof module !== 'undefined' && module.exports) {
    module.exports = HexRenderer;
}
