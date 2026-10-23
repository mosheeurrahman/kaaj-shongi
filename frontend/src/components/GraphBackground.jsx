const nodes = [
  [80, 90], [220, 200], [160, 380], [330, 90], [420, 300], [300, 500], [560, 160],
  [640, 380], [540, 540], [780, 100], [860, 260], [760, 470], [930, 420], [950, 80],
];

const edges = [
  [0, 1], [1, 2], [0, 3], [3, 1], [1, 4], [2, 5], [4, 5], [3, 6], [4, 6], [4, 7],
  [6, 9], [7, 10], [6, 10], [7, 11], [8, 7], [5, 8], [9, 10], [10, 12], [11, 12],
  [9, 13], [10, 13],
];

export default function GraphBackground() {
  return (
    <svg
      className="graph-bg"
      viewBox="0 0 1000 600"
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
    >
      <g className="graph-edges">
        {edges.map(([a, b], i) => (
          <line
            key={i}
            x1={nodes[a][0]}
            y1={nodes[a][1]}
            x2={nodes[b][0]}
            y2={nodes[b][1]}
          />
        ))}
      </g>
      <g className="graph-nodes">
        {nodes.map(([x, y], i) => (
          <circle
            key={i}
            cx={x}
            cy={y}
            r={i % 3 === 0 ? 7 : 5}
            style={{ animationDelay: `${(i % 7) * 0.5}s` }}
          />
        ))}
      </g>
    </svg>
  );
}