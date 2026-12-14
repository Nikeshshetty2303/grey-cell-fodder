// One-off motion for things the user just did. The feed is rebuilt on many unrelated repaints,
// so animations are triggered from here instead of being tied to freshly created nodes.
// The keyframes in styles.css only exist when the user has not asked for reduced motion.
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(.22, .8, .24, 1)";
const STAGGER = 35;
const LAST_STEP = 6; // later cards arrive together, so long feeds do not trickle in
const ENTER_MS = 240 + LAST_STEP * STAGGER;

let scene = null;
let since = 0;

// Drop the class once played or cancelled (view hidden), so showing the view again does not
// replay it. Match on the keyframe name: the pop runs on the button's icon, not the button.
function playOnce(node, name, keyframes) {
  node.classList.add(name);
  const done = (event) => {
    if (event.animationName !== keyframes) return;
    node.classList.remove(name);
    node.removeEventListener("animationend", done);
    node.removeEventListener("animationcancel", done);
  };
  node.addEventListener("animationend", done);
  node.addEventListener("animationcancel", done);
}

// Cards rise in when the scene (run, lane, filter) changes. A repaint of the same scene while
// they are still arriving resumes where they were rather than restarting or cutting off.
export function enter(nodes, key) {
  const now = performance.now();
  if (key !== scene) {
    scene = key;
    since = now;
  }
  const elapsed = now - since;
  if (elapsed >= ENTER_MS) return;
  nodes.forEach((node, index) => {
    node.style.animationDelay = `${Math.min(index, LAST_STEP) * STAGGER - elapsed}ms`;
    playOnce(node, "enter", "rise");
  });
}

export function pop(button) {
  playOnce(button, "pop", "pop");
}

// Show uses glide(), which cancels this animation along with its pending dismissal.
export function fadeSkipped(item) {
  const fade = item.animate([{ opacity: 1 }, { opacity: 0 }], {
    delay: 5000, duration: reduced.matches ? 0 : 250, easing: "ease-out", fill: "forwards",
  });
  const pause = () => fade.pause();
  const resume = () => {
    // Show moves focus before the cancelled animation's cleanup event arrives.
    if (fade.playState === "paused" && item.classList.contains("rated-down")) fade.play();
  };
  item.addEventListener("focusin", pause);
  item.addEventListener("focusout", resume);
  fade.onfinish = fade.oncancel = () => {
    item.removeEventListener("focusin", pause);
    item.removeEventListener("focusout", resume);
    if (fade.playState === "finished" && item.classList.contains("rated-down")) item.hidden = true;
  };
}

// Apply a change that alters an element's height, and ease between the two heights.
export function glide(node, change) {
  const from = node.offsetHeight;
  node.getAnimations().forEach((animation) => animation.cancel());
  change();
  if (reduced.matches) return;
  node.animate(
    [
      { height: `${from}px`, overflow: "hidden" },
      { height: `${node.offsetHeight}px`, overflow: "hidden" },
    ],
    { duration: 220, easing: EASE },
  );
}

// Keep the sliding thumb of a segmented control under its pressed button. Watching the DOM
// covers rebuilt buttons, and watching the size covers hidden views and late fonts.
export function segmented(container) {
  const place = () => {
    const on = container.querySelector('[aria-pressed="true"]');
    if (!on?.offsetWidth) return;
    const box = { x: on.offsetLeft, y: on.offsetTop, w: on.offsetWidth, h: on.offsetHeight };
    for (const [name, value] of Object.entries(box)) container.style.setProperty(`--thumb-${name}`, `${value}px`);
    // Only slide after the first placement, or the thumb would grow in from the corner.
    requestAnimationFrame(() => container.classList.add("ready"));
  };
  new MutationObserver(place).observe(container, { subtree: true, childList: true, attributeFilter: ["aria-pressed"] });
  new ResizeObserver(place).observe(container);
}

// Crossfade a whole-page change where the browser supports it.
export function crossfade(change) {
  if (reduced.matches || !document.startViewTransition) change();
  else document.startViewTransition(change);
}
