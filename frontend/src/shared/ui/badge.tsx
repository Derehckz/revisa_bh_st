import { type HTMLAttributes } from "react";
import { TONE_CLASSES, type Tone } from "@/shared/lib/status-tone";
import { cn } from "@/shared/lib/utils";

interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: Tone;
}

export function Badge({ className, tone = "default", ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md px-2 py-0.5 text-2xs font-semibold tracking-wide",
        TONE_CLASSES[tone],
        className
      )}
      {...props}
    />
  );
}
