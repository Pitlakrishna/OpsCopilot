import { useEffect, useRef } from 'react';
import * as d3 from 'd3';
import type { ServiceMetricPoint } from '../../types/api';

interface LatencySeriesChartProps {
  points: ServiceMetricPoint[];
  baselineMs: number;
  peakMs: number;
  peakTimestamp: string;
  isLogVolume?: boolean;
}

export function LatencySeriesChart({
  points,
  baselineMs,
  peakMs,
  peakTimestamp,
  isLogVolume = false,
}: LatencySeriesChartProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const unit = isLogVolume ? 'logs/min' : 'ms';

  useEffect(() => {
    const svgEl = svgRef.current;
    if (!svgEl) return;

    const svg = d3.select(svgEl);
    svg.selectAll('*').remove();

    const width = 600;
    const height = 180;
    const margin = { top: 20, right: 20, bottom: 28, left: 48 };
    const innerWidth = width - margin.left - margin.right;
    const innerHeight = height - margin.top - margin.bottom;

    const byTs = new Map<string, number>();
    for (const pt of points) {
      const prev = byTs.get(pt.timestamp) ?? 0;
      if (pt.p95_latency_ms > prev) {
        byTs.set(pt.timestamp, pt.p95_latency_ms);
      }
    }
    const series = Array.from(byTs.entries())
      .map(([ts, value]) => ({ date: new Date(ts), ts, value }))
      .sort((a, b) => a.date.getTime() - b.date.getTime());

    if (series.length === 0) return;

    const xExtent = d3.extent(series, (d) => d.date) as [Date, Date];
    const maxVal = Math.max(isLogVolume ? 1 : 1500, d3.max(series, (d) => d.value) ?? (isLogVolume ? 1 : 1500));

    const x = d3.scaleUtc().domain(xExtent).range([0, innerWidth]);
    const y = d3.scaleLinear().domain([0, maxVal * 1.08]).nice().range([innerHeight, 0]);

    const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

    const yTicks = y.ticks(4);
    g.selectAll('.gridline')
      .data(yTicks)
      .enter()
      .append('line')
      .attr('x1', 0)
      .attr('x2', innerWidth)
      .attr('y1', (d) => y(d))
      .attr('y2', (d) => y(d))
      .attr('stroke', '#C4C5D7')
      .attr('stroke-width', 1)
      .attr('stroke-dasharray', (d) => (d === 0 ? '' : '3 3'));

    g.selectAll('.y-label')
      .data(yTicks)
      .enter()
      .append('text')
      .attr('x', -8)
      .attr('y', (d) => y(d) + 4)
      .attr('text-anchor', 'end')
      .attr('font-size', '11px')
      .attr('fill', '#434655')
      .attr('font-family', 'Source Code Pro, monospace')
      .text((d) => String(d));

    const area = d3
      .area<{ date: Date; value: number }>()
      .x((d) => x(d.date))
      .y0(innerHeight)
      .y1((d) => y(d.value));

    g.append('path')
      .datum(series)
      .attr('fill', '#0037B0')
      .attr('opacity', 0.1)
      .attr('d', area);

    const line = d3
      .line<{ date: Date; value: number }>()
      .x((d) => x(d.date))
      .y((d) => y(d.value));

    g.append('path')
      .datum(series)
      .attr('fill', 'none')
      .attr('stroke', '#0037B0')
      .attr('stroke-width', 2.5)
      .attr('stroke-linecap', 'round')
      .attr('stroke-linejoin', 'round')
      .attr('d', line);

    const peakPoint = series.reduce((best, cur) => (cur.value > best.value ? cur : best), series[0]);
    const px = x(peakPoint.date);
    const py = y(peakPoint.value);

    g.append('circle')
      .attr('cx', px)
      .attr('cy', py)
      .attr('r', 5)
      .attr('fill', '#B45309')
      .attr('stroke', '#FFFFFF')
      .attr('stroke-width', 2);

    const calloutX = Math.min(innerWidth - 92, Math.max(4, px + 10));
    const calloutY = Math.max(0, py - 12);

    g.append('rect')
      .attr('x', calloutX)
      .attr('y', calloutY)
      .attr('width', 86)
      .attr('height', 22)
      .attr('rx', 6)
      .attr('fill', '#FEF3C7')
      .attr('stroke', '#F59E0B')
      .attr('stroke-width', 1);

    g.append('text')
      .attr('x', calloutX + 43)
      .attr('y', calloutY + 15)
      .attr('text-anchor', 'middle')
      .attr('font-size', '11px')
      .attr('font-weight', '600')
      .attr('fill', '#78350F')
      .attr('font-family', 'Source Code Pro, monospace')
      .text(`${Math.round(peakPoint.value).toLocaleString()} ${unit}`);

    const xTicks = x.ticks(5);
    const fmt = d3.utcFormat('%H:%M');
    g.selectAll('.x-label')
      .data(xTicks)
      .enter()
      .append('text')
      .attr('x', (d) => x(d))
      .attr('y', innerHeight + 18)
      .attr('text-anchor', 'middle')
      .attr('font-size', '11px')
      .attr('fill', '#434655')
      .attr('font-family', 'Source Code Pro, monospace')
      .text((d) => fmt(d));
  }, [points, isLogVolume, unit]);

  const peakTimeLabel = peakTimestamp ? peakTimestamp.slice(11, 16) : '14:20';

  return (
    <div className="flex flex-col gap-gutter-sm">
      <div className="flex items-center justify-between gap-gutter-sm flex-wrap">
        <div className="flex flex-col">
          <h3 className="font-title text-title-md text-light-on-surface">
            {isLogVolume ? 'Grafana Loki log volume (logs/min)' : 'API latency (ms) over the last 24h'}
          </h3>
          <span className="font-body text-body-sm text-light-on-surface-variant">
            {isLogVolume ? 'Live log entries per minute · UTC buckets' : 'p95 response time · UTC buckets'}
          </span>
        </div>
        <div className="flex items-center gap-gutter-md tabular-nums">
          <div className="flex items-center gap-gutter-xs">
            <span className="w-2 h-2 rounded-full bg-light-primary" aria-hidden="true" />
            <span className="font-mono text-mono-sm text-light-on-surface-variant">
              Baseline: {Math.round(baselineMs)} {unit}
            </span>
          </div>
          <div className="flex items-center gap-gutter-xs">
            <span className="w-2 h-2 rounded-full bg-warning" aria-hidden="true" />
            <span className="font-mono text-mono-sm text-warning">
              Peak: {Math.round(peakMs).toLocaleString()} {unit} ({peakTimeLabel})
            </span>
          </div>
        </div>
      </div>

      <div className="rounded bg-light-surface-container-low border border-light-outline-variant p-gutter-sm">
        <svg
          ref={svgRef}
          viewBox="0 0 600 180"
          className="w-full h-44"
          role="img"
          aria-label="D3.js line chart of API latency in milliseconds over the last 24 hours"
        />
      </div>
    </div>
  );
}
