<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import type { GraphEdge, GraphNode, KnowledgeGraphData } from "../types/api";

const props = defineProps<{
  graph: KnowledgeGraphData;
}>();

const emit = defineEmits<{
  confirmEdge: [edgeId: number];
  askEntity: [entityName: string];
}>();

interface PositionedNode {
  node: GraphNode;
  x: number;
  y: number;
  r: number;
}

const VIEW_W = 860;
const VIEW_H = 440;

const positions = reactive<Record<number, { x: number; y: number }>>({});
const selectedNodeId = ref<number | null>(null);
const zoom = ref(1);
const pan = reactive({ x: 0, y: 0 });
const panning = ref(false);
const panOrigin = reactive({ x: 0, y: 0, startX: 0, startY: 0 });
const draggingNodeId = ref<number | null>(null);
const svgRef = ref<SVGSVGElement | null>(null);

const TYPE_LABEL: Record<string, string> = {
  knowledge_base: "知识库",
  document: "文档",
  note: "笔记",
  concept: "概念",
};

function nodeRadius(type: string): number {
  if (type === "knowledge_base") return 22;
  if (type === "document") return 16;
  if (type === "note") return 14;
  return 11;
}

function layoutNodes(nodes: GraphNode[]) {
  const cx = VIEW_W / 2;
  const cy = VIEW_H / 2;
  const groups: Record<string, GraphNode[]> = {
    knowledge_base: [],
    document: [],
    note: [],
    concept: [],
  };
  for (const n of nodes) {
    (groups[n.node_type] ?? groups.concept).push(n);
  }

  const placeRing = (items: GraphNode[], rx: number, ry: number, offset = 0) => {
    const count = items.length;
    if (count === 0) return;
    if (count === 1 && rx === 0) {
      positions[items[0].id] = { x: cx, y: cy };
      return;
    }
    items.forEach((item, idx) => {
      const angle = offset + (2 * Math.PI * idx) / count;
      positions[item.id] = {
        x: Math.round(cx + rx * Math.cos(angle)),
        y: Math.round(cy + ry * Math.sin(angle)),
      };
    });
  };

  placeRing(groups.knowledge_base, groups.knowledge_base.length > 1 ? 60 : 0, 40);
  placeRing(groups.document, 155, 105, -Math.PI / 2);
  placeRing(groups.note, 235, 145, Math.PI / 6);
  placeRing(groups.concept, 330, 180, -Math.PI / 4);

  // 轻量物理弹簧-斥力松弛（Force-Directed Relaxation，50 步收敛防重叠并聚拢相连实体）
  const ids = nodes.map((n) => n.id);
  if (ids.length <= 1 || ids.length > 120) return;
  for (let step = 0; step < 45; step += 1) {
    const dxMap: Record<number, number> = {};
    const dyMap: Record<number, number> = {};
    for (const id of ids) {
      dxMap[id] = 0;
      dyMap[id] = 0;
    }
    for (let i = 0; i < ids.length; i += 1) {
      for (let j = i + 1; j < ids.length; j += 1) {
        const a = positions[ids[i]];
        const b = positions[ids[j]];
        if (!a || !b) continue;
        const dx = a.x - b.x || 0.5;
        const dy = a.y - b.y || 0.5;
        const distSq = Math.max(400, dx * dx + dy * dy);
        const rep = 1600 / distSq;
        dxMap[ids[i]] += dx * rep;
        dyMap[ids[i]] += dy * rep;
        dxMap[ids[j]] -= dx * rep;
        dyMap[ids[j]] -= dy * rep;
      }
    }
    for (const e of props.graph.edges) {
      const a = positions[e.source_node_id];
      const b = positions[e.target_node_id];
      if (!a || !b) continue;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const dist = Math.hypot(dx, dy) || 1;
      const force = (dist - 105) * 0.035;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      if (dxMap[e.source_node_id] !== undefined) {
        dxMap[e.source_node_id] += fx;
        dyMap[e.source_node_id] += fy;
      }
      if (dxMap[e.target_node_id] !== undefined) {
        dxMap[e.target_node_id] -= fx;
        dyMap[e.target_node_id] -= fy;
      }
    }
    for (const id of ids) {
      const p = positions[id];
      if (!p) continue;
      p.x = Math.round(Math.min(VIEW_W - 48, Math.max(48, p.x + dxMap[id] * 0.35 + (cx - p.x) * 0.015)));
      p.y = Math.round(Math.min(VIEW_H - 36, Math.max(36, p.y + dyMap[id] * 0.35 + (cy - p.y) * 0.015)));
    }
  }
}

watch(
  () => props.graph.nodes,
  (nodes) => {
    layoutNodes(nodes);
    if (selectedNodeId.value !== null && !nodes.some((n) => n.id === selectedNodeId.value)) {
      selectedNodeId.value = null;
    }
  },
  { immediate: true },
);

const positionedNodes = computed<PositionedNode[]>(() =>
  props.graph.nodes.map((node) => {
    const p = positions[node.id] ?? { x: VIEW_W / 2, y: VIEW_H / 2 };
    return { node, x: p.x, y: p.y, r: nodeRadius(node.node_type) };
  }),
);

const nodeMap = computed(() => {
  const m = new Map<number, PositionedNode>();
  for (const pn of positionedNodes.value) m.set(pn.node.id, pn);
  return m;
});

const neighborIds = computed(() => {
  const set = new Set<number>();
  if (selectedNodeId.value === null) return set;
  set.add(selectedNodeId.value);
  for (const e of props.graph.edges) {
    if (e.source_node_id === selectedNodeId.value) set.add(e.target_node_id);
    if (e.target_node_id === selectedNodeId.value) set.add(e.source_node_id);
  }
  return set;
});

const selectedNode = computed(() =>
  selectedNodeId.value !== null ? nodeMap.value.get(selectedNodeId.value)?.node ?? null : null,
);

const selectedEdges = computed<GraphEdge[]>(() => {
  if (selectedNodeId.value === null) return [];
  return props.graph.edges.filter(
    (e) => e.source_node_id === selectedNodeId.value || e.target_node_id === selectedNodeId.value,
  );
});

function isEdgeHighlighted(e: GraphEdge): boolean {
  if (selectedNodeId.value === null) return true;
  return e.source_node_id === selectedNodeId.value || e.target_node_id === selectedNodeId.value;
}

function isNodeHighlighted(id: number): boolean {
  if (selectedNodeId.value === null) return true;
  return neighborIds.value.has(id);
}

function shortLabel(name: string): string {
  return name.length > 12 ? `${name.slice(0, 11)}…` : name;
}

function nodeNameById(id: number): string {
  return nodeMap.value.get(id)?.node.name ?? `#${id}`;
}

function handleWheel(e: WheelEvent) {
  e.preventDefault();
  const delta = e.deltaY > 0 ? -0.12 : 0.12;
  zoom.value = Math.min(2.4, Math.max(0.45, Number((zoom.value + delta).toFixed(2))));
}

function startPan(e: PointerEvent) {
  if (draggingNodeId.value !== null) return;
  panning.value = true;
  panOrigin.x = pan.x;
  panOrigin.y = pan.y;
  panOrigin.startX = e.clientX;
  panOrigin.startY = e.clientY;
}

function startDragNode(id: number, e: PointerEvent) {
  e.stopPropagation();
  draggingNodeId.value = id;
  selectedNodeId.value = id;
}

function onPointerMove(e: PointerEvent) {
  if (draggingNodeId.value !== null && svgRef.value) {
    const rect = svgRef.value.getBoundingClientRect();
    const sx = ((e.clientX - rect.left) / rect.width) * VIEW_W;
    const sy = ((e.clientY - rect.top) / rect.height) * VIEW_H;
    positions[draggingNodeId.value] = {
      x: Math.round((sx - pan.x) / zoom.value),
      y: Math.round((sy - pan.y) / zoom.value),
    };
    return;
  }
  if (panning.value) {
    pan.x = panOrigin.x + (e.clientX - panOrigin.startX);
    pan.y = panOrigin.y + (e.clientY - panOrigin.startY);
  }
}

function endPointer() {
  panning.value = false;
  draggingNodeId.value = null;
}

function zoomBy(delta: number) {
  zoom.value = Math.min(2.4, Math.max(0.45, Number((zoom.value + delta).toFixed(2))));
}

function resetView() {
  zoom.value = 1;
  pan.x = 0;
  pan.y = 0;
  layoutNodes(props.graph.nodes);
}
</script>

<template>
  <div class="graph-canvas-wrap">
    <div class="graph-toolbar">
      <div class="legend-row">
        <span class="legend-item"><i class="dot kb" />知识库</span>
        <span class="legend-item"><i class="dot doc" />文档</span>
        <span class="legend-item"><i class="dot note" />笔记</span>
        <span class="legend-item"><i class="dot concept" />概念</span>
      </div>
      <div class="zoom-controls">
        <button type="button" class="tool-btn" title="缩小" @click="zoomBy(-0.2)">−</button>
        <span class="zoom-val tabular-nums">{{ Math.round(zoom * 100) }}%</span>
        <button type="button" class="tool-btn" title="放大" @click="zoomBy(0.2)">+</button>
        <button type="button" class="tool-btn" title="复位视图" @click="resetView">复位</button>
      </div>
    </div>

    <svg
      ref="svgRef"
      class="graph-svg"
      :viewBox="`0 0 ${VIEW_W} ${VIEW_H}`"
      @wheel="handleWheel"
      @pointerdown="startPan"
      @pointermove="onPointerMove"
      @pointerup="endPointer"
      @pointerleave="endPointer"
      @click.self="selectedNodeId = null"
    >
      <g :transform="`translate(${pan.x}, ${pan.y}) scale(${zoom})`">
        <g class="edges-layer">
          <template v-for="e in graph.edges" :key="e.id">
            <line
              v-if="nodeMap.get(e.source_node_id) && nodeMap.get(e.target_node_id)"
              :x1="nodeMap.get(e.source_node_id)!.x"
              :y1="nodeMap.get(e.source_node_id)!.y"
              :x2="nodeMap.get(e.target_node_id)!.x"
              :y2="nodeMap.get(e.target_node_id)!.y"
              class="graph-edge"
              :class="{
                suggested: e.status === 'suggested',
                dimmed: !isEdgeHighlighted(e),
                highlighted: selectedNodeId !== null && isEdgeHighlighted(e),
              }"
            />
          </template>
        </g>

        <g class="nodes-layer">
          <g
            v-for="pn in positionedNodes"
            :key="pn.node.id"
            class="graph-node"
            :class="[
              `type-${pn.node.node_type}`,
              {
                selected: selectedNodeId === pn.node.id,
                dimmed: !isNodeHighlighted(pn.node.id),
              },
            ]"
            :transform="`translate(${pn.x}, ${pn.y})`"
            @pointerdown="startDragNode(pn.node.id, $event)"
          >
            <circle :r="pn.r" class="node-circle" />
            <text :y="pn.r + 14" text-anchor="middle" class="node-label">
              {{ shortLabel(pn.node.name) }}
            </text>
          </g>
        </g>
      </g>
    </svg>

    <aside v-if="selectedNode" class="node-inspector">
      <div class="inspector-head">
        <div>
          <span class="inspector-type">{{ TYPE_LABEL[selectedNode.node_type] || selectedNode.node_type }}</span>
          <h3 class="inspector-title">{{ selectedNode.name }}</h3>
        </div>
        <button type="button" class="close-btn" @click="selectedNodeId = null">×</button>
      </div>
      <button
        type="button"
        class="confirm-mini-btn"
        @click="emit('askEntity', selectedNode.name)"
      >
        围绕「{{ shortLabel(selectedNode.name) }}」发起深度提问
      </button>
      <div v-if="selectedEdges.length > 0" class="inspector-edges">
        <div v-for="e in selectedEdges" :key="e.id" class="inspector-edge-row">
          <span class="inspector-edge-text">
            {{ nodeNameById(e.source_node_id) }} → {{ nodeNameById(e.target_node_id) }}
            <em>({{ e.relation_type }})</em>
          </span>
          <button
            v-if="e.status === 'suggested'"
            type="button"
            class="confirm-mini-btn"
            @click="emit('confirmEdge', e.id)"
          >
            确认
          </button>
          <span v-else class="confirmed-mini">已确认</span>
        </div>
      </div>
      <p v-else class="inspector-empty">该节点暂无关联边。</p>
    </aside>
  </div>
</template>

<style scoped>
.graph-canvas-wrap {
  position: relative;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  background: var(--bg-subtle);
  overflow: hidden;
}

.graph-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-2) var(--sp-3);
  border-bottom: 1px solid var(--border-subtle);
  background: var(--bg-surface);
}

.legend-row {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  font-size: var(--text-xs);
  color: var(--text-secondary);
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}

.dot.kb {
  background: var(--accent);
}

.dot.doc {
  background: var(--success);
}

.dot.note {
  background: var(--warning);
}

.dot.concept {
  background: var(--text-tertiary);
}

.zoom-controls {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
}

.zoom-val {
  min-width: 40px;
  text-align: center;
  font-size: var(--text-xs);
  color: var(--text-secondary);
}

.tool-btn {
  padding: 2px var(--sp-2);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: var(--text-xs);
  cursor: pointer;
}

.tool-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.graph-svg {
  display: block;
  width: 100%;
  height: 400px;
  cursor: grab;
  user-select: none;
}

.graph-svg:active {
  cursor: grabbing;
}

.graph-edge {
  stroke: var(--border-strong);
  stroke-width: 1.4;
  transition: opacity 0.15s ease;
}

.graph-edge.suggested {
  stroke-dasharray: 4 3;
}

.graph-edge.highlighted {
  stroke: var(--accent);
  stroke-width: 2;
}

.graph-edge.dimmed {
  opacity: 0.18;
}

.graph-node {
  cursor: pointer;
  transition: opacity 0.15s ease;
}

.graph-node.dimmed {
  opacity: 0.25;
}

.node-circle {
  stroke: var(--bg-surface);
  stroke-width: 2;
}

.type-knowledge_base .node-circle {
  fill: var(--accent);
}

.type-document .node-circle {
  fill: var(--success);
}

.type-note .node-circle {
  fill: var(--warning);
}

.type-concept .node-circle {
  fill: var(--text-tertiary);
}

.graph-node.selected .node-circle {
  stroke: var(--accent);
  stroke-width: 3;
}

.node-label {
  font-size: 11px;
  fill: var(--text-primary);
  pointer-events: none;
}

.node-inspector {
  position: absolute;
  right: var(--sp-3);
  bottom: var(--sp-3);
  width: 280px;
  max-height: 220px;
  overflow-y: auto;
  padding: var(--sp-3);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  box-shadow: var(--shadow-md);
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.inspector-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--sp-2);
}

.inspector-type {
  font-size: var(--text-xs);
  color: var(--accent);
  font-weight: 500;
}

.inspector-title {
  margin: 2px 0 0;
  font-size: var(--text-sm);
  color: var(--text-primary);
  word-break: break-word;
}

.close-btn {
  border: none;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
}

.inspector-edges {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.inspector-edge-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
  font-size: var(--text-xs);
  color: var(--text-secondary);
}

.inspector-edge-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.confirm-mini-btn {
  flex-shrink: 0;
  padding: 2px var(--sp-2);
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 11px;
  cursor: pointer;
}

.confirmed-mini {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

.inspector-empty {
  margin: 0;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}
</style>
