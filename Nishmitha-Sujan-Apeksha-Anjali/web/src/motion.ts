import type { Transition } from "motion/react";

// The easing curves and default durations of Uber's Base design system: https://base.uber.com, Motion, Timing.
type Curve = [number, number, number, number];
const move: Curve = [0.83, 0, 0.17, 1], enter: Curve = [0.22, 1, 0.36, 1], dismiss: Curve = [0.11, 0, 0.5, 0];

export const moving: Transition = { duration: 0.5, ease: move };
export const entering: Transition = { duration: 0.5, ease: enter };
export const dismissing: Transition = { duration: 0.2, ease: dismiss };
export const fading: Transition = { duration: 0.2, ease: "linear" };

/** Rises into place. With reduced motion, Motion drops the movement and keeps the fade. */
export const rise = (delay = 0) => ({
  initial: { opacity: 0, y: 16 },
  animate: { opacity: 1, y: 0, transition: { ...entering, delay } },
  exit: { opacity: 0, transition: fading },
});
