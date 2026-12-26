import { flushSync } from "react-dom";
import type { Transition } from "motion/react";

// The easing curves and default durations of Uber's Base design system: https://base.uber.com, Motion, Timing.
type Curve = [number, number, number, number];
const move: Curve = [0.4, 0, 0.2, 1], enter: Curve = [0.22, 1, 0.36, 1], dismiss: Curve = [0.4, 0, 0.7, 0.4];

export const moving: Transition = { duration: 0.36, ease: move };
export const entering: Transition = { duration: 0.38, ease: enter };
export const dismissing: Transition = { duration: 0.2, ease: dismiss };
export const fading: Transition = { duration: 0.2, ease: "linear" };

/** Rises into place. With reduced motion, Motion drops the movement and keeps the fade. */
export const rise = (delay = 0) => ({
  initial: { opacity: 0, y: 10 },
  animate: { opacity: 1, y: 0, transition: { ...entering, delay } },
  exit: { opacity: 0, transition: fading },
});

export const slidePanel = {
  initial: { x: "100%", opacity: 0 },
  animate: { x: 0, opacity: 1, transition: entering },
  exit: { x: "100%", opacity: 0, transition: dismissing },
};

// Commit the new screen and scroll origin in the same snapshot.
export async function switchScreen(update: () => void) {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden) {
    update();
    return;
  }
  const transition = document.startViewTransition(() => flushSync(update));
  await transition.updateCallbackDone;
}

let themeTransition: ViewTransition | undefined;

export function switchTheme(button: HTMLButtonElement, update: () => void) {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden) {
    update();
    return;
  }
  const root = document.documentElement;
  const { left, top, width, height } = button.getBoundingClientRect();
  const x = left + width / 2, y = top + height / 2;
  const radius = Math.ceil(Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)));
  root.style.setProperty("--theme-origin", `${x}px ${y}px`);
  root.style.setProperty("--theme-radius", `${radius}px`);
  root.classList.add("switching-theme");
  const transition = document.startViewTransition(() => flushSync(update));
  themeTransition = transition;
  const cleanup = () => {
    if (themeTransition !== transition) return;
    themeTransition = undefined;
    root.classList.remove("switching-theme");
    root.style.removeProperty("--theme-origin");
    root.style.removeProperty("--theme-radius");
  };
  void transition.finished.then(cleanup, cleanup);
}
