import React, { useRef } from "react";
import { useReducedMotion } from "../lib/useReducedMotion";

interface SpotlightCardProps extends React.HTMLAttributes<HTMLDivElement> {
  tilt?: boolean;
  glowColor?: string;
}

export const SpotlightCard: React.FC<SpotlightCardProps> = ({
  children,
  className = "",
  tilt = false,
  glowColor = "rgba(255, 255, 255, 0.065)",
  onPointerMove,
  onPointerLeave,
  ...props
}) => {
  const ref = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    onPointerMove?.(event);
    if (!ref.current || event.pointerType !== "mouse") return;
    const rect = ref.current.getBoundingClientRect();
    const px = (event.clientX - rect.left) / rect.width;
    const py = (event.clientY - rect.top) / rect.height;
    ref.current.style.setProperty("--spot-x", `${px * 100}%`);
    ref.current.style.setProperty("--spot-y", `${py * 100}%`);
    if (tilt && !reduced) {
      ref.current.style.setProperty("--tilt-x", `${(0.5 - py) * 3.5}deg`);
      ref.current.style.setProperty("--tilt-y", `${(px - 0.5) * 3.5}deg`);
    }
  };

  const handlePointerLeave = (event: React.PointerEvent<HTMLDivElement>) => {
    onPointerLeave?.(event);
    if (!ref.current) return;
    ref.current.style.setProperty("--spot-x", "50%");
    ref.current.style.setProperty("--spot-y", "50%");
    ref.current.style.setProperty("--tilt-x", "0deg");
    ref.current.style.setProperty("--tilt-y", "0deg");
  };

  return (
    <div
      ref={ref}
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      style={{ "--spot-color": glowColor } as React.CSSProperties}
      className={`nx-interactive-card relative overflow-hidden rounded-xl border border-white/[0.08] bg-[#09090B] ${tilt ? "nx-tilt-card" : ""} ${className}`}
      {...props}
    >
      <div className="relative z-10">{children}</div>
    </div>
  );
};
