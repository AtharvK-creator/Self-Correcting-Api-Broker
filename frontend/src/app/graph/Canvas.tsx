'use client';
import cytoscape, { Core } from 'cytoscape';
import { useEffect, useRef } from 'react';
import { Maximize, Minus, Plus, Shuffle } from 'lucide-react';
import { colors, Edge, Node } from './data';
import s from './graph.module.css';

type Props = {
  nodes: Map<string, Node>; edges: Map<string, Edge>; selected: string;
  onSelect: (id: string) => void;
};

function layout(cy: Core) {
  cy.layout({name: 'cose', animate: false, randomize: true, padding: 48,
    idealEdgeLength: () => 120, nodeRepulsion: () => 13000, numIter: 350}).run();
}

export default function Canvas({ nodes, edges, selected, onSelect }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const core = useRef<Core | null>(null);
  const callback = useRef(onSelect);
  callback.current = onSelect;

  useEffect(() => {
    const container = host.current!;
    const cy = cytoscape({
      container, minZoom: .035, maxZoom: 4, pixelRatio: 1,
      textureOnViewport: true, boxSelectionEnabled: false, autounselectify: true,
      style: [
        {selector: 'node', style: {
          width: 24, height: 24, 'background-color': 'data(color)', label: 'data(title)',
          'font-size': 14, 'font-family': 'system-ui', color: '#dce7ff', 'text-margin-y': 6,
          'text-background-color': '#0e1727', 'text-background-opacity': .85, 'text-background-padding': '2px',
          'min-zoomed-font-size': 8, 'border-width': 2, 'border-color': '#0e1727',
        }},
        {selector: 'node[kind = "APPLICATION"]', style: {width: 40, height: 40, shape: 'hexagon'}},
        {selector: 'node[kind = "FAILURE_PATTERN"]', style: {shape: 'diamond', width: 34, height: 34}},
        {selector: 'node.active', style: {'border-color': '#fff', 'border-width': 4, 'min-zoomed-font-size': 0}},
        {selector: 'edge', style: {
          width: 1.5, 'curve-style': 'bezier', 'line-color': '#526787',
          'target-arrow-shape': 'triangle', 'target-arrow-color': '#8296b6',
          label: 'data(title)', 'font-size': 11, 'min-zoomed-font-size': 10,
          'text-rotation': 'autorotate', 'text-margin-y': -8, color: '#9aabc4',
        }},
        {selector: 'edge[verification = "INFERRED"]', style: {'line-style': 'dashed', 'line-color': '#dea955'}},
        {selector: 'edge[verification = "UNVERIFIED"]', style: {'line-style': 'dotted'}},
        {selector: 'edge.active', style: {width: 2.5, 'line-color': '#81c6ff'}},
      ],
    });
    core.current = cy;
    cy.on('tap', 'node', e => callback.current(e.target.id()));
    cy.on('tap', 'edge', e => callback.current(e.target.source().id()));
    const observer = new ResizeObserver(() => cy.resize());
    observer.observe(container);
    return () => { observer.disconnect(); cy.destroy(); core.current = null; };
  }, []);

  useEffect(() => {
    const cy = core.current!;
    const added = [...nodes.values()].filter(n => !cy.hasElementWithId(n.id));
    const anchor = cy.getElementById(selected);
    const center = anchor.length ? {...anchor.position()} : {x: 0, y: 0};
    const initial = added.length === nodes.size;
    cy.batch(() => {
      cy.nodes().filter(n => !nodes.has(n.id())).remove();
      cy.edges().filter(e => !edges.has(e.id())).remove();
      // Continue outwards from the selected node without displacing dragged nodes.
      const occupied = new Set<string>();
      function cell(x: number, y: number) {
        return Math.round(x / 90) + ':' + Math.round(y / 72);
      }
      cy.nodes().forEach(n => { occupied.add(cell(n.position().x, n.position().y)); });
      let slot = 0;
      added.forEach(n => {
        let x: number, y: number;
        do {
          const angle = ++slot * 2.39996323;
          const radius = 75 * Math.sqrt(slot + 2);
          x = center.x + radius * Math.cos(angle);
          y = center.y + radius * Math.sin(angle);
        } while (occupied.has(cell(x, y)));
        occupied.add(cell(x, y));
        cy.add({group: 'nodes', data: {id: n.id, kind: n.type, color: colors[n.type] || '#9baecc',
          title: n.label.length > 27 ? n.label.slice(0, 25) + '…' : n.label},
          position: {x, y}});
      });
      for (const [id, e] of edges) {
        if (!cy.hasElementWithId(id)) cy.add({group: 'edges', data: {
          id, source: e.source, target: e.target, title: e.edge_type, verification: e.verification,
        }});
      }
      cy.elements('.active').removeClass('active');
      const current = cy.getElementById(selected);
      current.addClass('active');
      current.connectedEdges().addClass('active');
    });
    if (nodes.size === 1) { cy.zoom(1); cy.center(); }
    else if (initial && nodes.size) layout(cy);
    else if (added.length) cy.fit(undefined, 45);
  }, [nodes, edges, selected]);

  function zoom(factor: number) {
    const cy = core.current!;
    cy.zoom({level: cy.zoom() * factor, renderedPosition: {x: cy.width()/2, y: cy.height()/2}});
  }
  return <>
    <div ref={host} className={s.canvas} role="img" aria-label="Directed problem graph. Use the node list to inspect by keyboard." />
    <div className={s.controls}>
      <button aria-label="Zoom in" onClick={() => zoom(1.35)}><Plus /></button>
      <button aria-label="Zoom out" onClick={() => zoom(1/1.35)}><Minus /></button>
      <button aria-label="Fit graph" onClick={() => core.current?.fit(undefined, 45)}><Maximize /></button>
      <button aria-label="Rearrange graph" onClick={() => layout(core.current!)}><Shuffle /></button>
    </div>
  </>;
}
