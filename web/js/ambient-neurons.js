const canvas = document.getElementById("ambient-neurons");
const context = canvas.getContext("2d");

if (context) animateNeurons(context);

function animateNeurons(ctx) {
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const root = document.documentElement;
  let width, height, nodes, connections, ink;
  let pointer = null;
  let frame = 0;
  let lastPaint = 0;

  function resize() {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    const scale = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);

    const spacing = Math.max(100, Math.sqrt(width * height / 95));
    const columns = Math.max(2, Math.ceil(width / spacing));
    const rows = Math.max(2, Math.ceil(height / spacing));
    nodes = Array.from({ length: rows * columns }, (_, index) => {
      const phase = index * 2.39996;
      return {
        x: (index % columns + .5 + Math.sin(phase * 2) * .4) * width / columns,
        y: (Math.floor(index / columns) + .5 + Math.cos(phase * 3) * .4) * height / rows,
        phase,
      };
    });
    connections = [];
    for (const [index, node] of nodes.entries()) {
      for (const neighbor of nodes.slice(index + 1)) {
        const distance = Math.hypot(node.x - neighbor.x, node.y - neighbor.y);
        if (distance < spacing * 1.33) connections.push({ node, neighbor, distance, spacing });
      }
    }
    draw(0);
  }

  function draw(time) {
    ctx.clearRect(0, 0, width, height);
    for (const node of nodes) {
      node.px = node.x + Math.sin(time * .24 + node.phase) * 8;
      node.py = node.y + Math.cos(time * .20 + node.phase) * 8;
      node.near = pointer ? Math.max(0, 1 - Math.hypot(node.px - pointer.x, node.py - pointer.y) / 150) : 0;
    }
    ctx.lineWidth = .7;
    ctx.strokeStyle = ink;
    ctx.fillStyle = ink;
    for (const { node, neighbor, distance, spacing } of connections) {
      const proximity = Math.max(node.near, neighbor.near);
      ctx.globalAlpha = .15 * (1 - distance / (spacing * 1.33)) + proximity * .22;
      ctx.beginPath();
      ctx.moveTo(node.px, node.py);
      ctx.lineTo(neighbor.px, neighbor.py);
      ctx.stroke();
    }
    for (const node of nodes) {
      ctx.globalAlpha = .20 + node.near * .38 + Math.sin(time + node.phase) * .06;
      ctx.beginPath();
      ctx.arc(node.px, node.py, 1.1 + node.near * 1.5, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function tick(timestamp) {
    if (timestamp - lastPaint >= 32) {
      draw(timestamp / 1000);
      lastPaint = timestamp;
    }
    frame = requestAnimationFrame(tick);
  }

  function updateMotion() {
    cancelAnimationFrame(frame);
    pointer = null;
    if (motion.matches) draw(0);
    else if (!document.hidden) frame = requestAnimationFrame(tick);
  }

  function updateTheme() {
    ink = root.dataset.theme === "light" ? "#34343c" : "#d4d4de";
    if (nodes && motion.matches) draw(0);
  }

  addEventListener("resize", resize);
  addEventListener("pointermove", (event) => {
    if (!motion.matches && event.pointerType === "mouse") pointer = { x: event.clientX, y: event.clientY };
  }, { passive: true });
  root.addEventListener("pointerleave", () => { pointer = null; });
  document.addEventListener("visibilitychange", updateMotion);
  motion.addEventListener("change", updateMotion);
  new MutationObserver(updateTheme).observe(root, { attributeFilter: ["data-theme"] });
  updateTheme();
  resize();
  updateMotion();
}
