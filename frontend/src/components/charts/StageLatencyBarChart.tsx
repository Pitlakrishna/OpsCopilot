import { useEffect, useRef } from 'react';
import * as d3 from 'd3';
import type { StageLatency } from '../../types/api';

interface StageLatencyBarChartProps {
  stages: StageLatency[];
}

const BAR_COLORS: Record<string, string> = {
  Routing: '#4D5B94',
  Retrieval: '#1D4ED8',
  Reranking: '#4D5B94',
  LLM: '#0037B0',
};

export function StageLatencyBarChart({ stages }: StageLatencyBarChartProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);

  useEffect(() => {
    const svgEl = svgRef.current;
    if (!svgEl) return;

    const svg = d3.select(svgEl);
    svg.selectAll('*').remove();

    const width = 380;
    const height = 220;
    const margin = { top: 24, right: 16, bottom: 32, left: 44 };
    const innerWidth = width - margin.left - margin.right;
    const innerHeight = height - margin.top - margin.bottom;

    const maxVal = Math.max(1000, d3.max(stages, (d) => d.mean_ms) ?? 1000);
    const x = d3
      .scaleBand()
      .domain(stages.map((s) => s.stage))
      .range([0, innerWidth])
      .padding(0.42);
    const y = d3.scaleLinear().domain([0, maxVal * 1.15]).nice().range([innerHeight, 0]);

    const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

    const yTicks = y.ticks(4);
    g.selectAll('.grid')
      .data(yTicks)
      .enter()
      .append('line')
      .attr('x1', 0)
      .attr('x2', innerWidth)
      .attr('y1', (d) => y(d))
      .attr('y2', (d) => y(d))
      .attr('stroke', (d) => (d === 0 ? '#C4C5D7' : '#E8E7F3'))
      .attr('stroke-width', 1);

    g.selectAll('.y-label')
      .data(yTicks)
      .enter()
      .append('text')
      .attr('x', -8)
      .attr('y', (d) => y(d) + 4)
      .attr('text-anchor', 'end')
      .attr('fill', '#434655')
      .attr('font-family', 'Source Code Pro, monospace')
      .attr('font-size', '11px')
      .text((d) => String(d));

    g.selectAll('.bar')
      .data(stages)
      .enter()
      .append('rect')
      .attr('x', (d) => x(d.stage) ?? 0)
      .attr('y', (d) => y(d.mean_ms))
      .attr('width', x.bandwidth())
      .attr('height', (d) => Math.max(2, innerHeight - y(d.mean_ms)))
      .attr('rx', 4)
      .attr('fill', (d) => BAR_COLORS[d.stage] ?? '#0037B0');

    g.selectAll('.val-label')
      .data(stages)
      .enter()
      .append('text')
      .attr('x', (d) => (x(d.stage) ?? 0) + x.bandwidth() / 2)
      .attr('y', (d) => y(d.mean_ms) - 8)
      .attr('text-anchor', 'middle')
      .attr('fill', '#1A1B23')
      .attr('font-family', 'Source Code Pro, monospace')
      .attr('font-size', '11px')
      .attr('font-weight', '600')
      .text((d) => `${d.mean_ms} ms`);

    g.selectAll('.x-label')
      .data(stages)
      .enter()
      .append('text')
      .attr('x', (d) => (x(d.stage) ?? 0) + x.bandwidth() / 2)
      .attr('y', innerHeight + 20)
      .attr('text-anchor', 'middle')
      .attr('fill', '#434655')
      .attr('font-family', 'Inter, sans-serif')
      .attr('font-size', '12px')
      .attr('font-weight', '600')
      .text((d) => d.stage);
  }, [stages]);

  return (
    <div className="w-full pt-gutter-xs">
      <svg
        ref={svgRef}
        viewBox="0 0 380 220"
        className="w-full h-auto"
        role="img"
        aria-label="D3.js bar chart of latency per agent stage"
      />
    </div>
  );
}
