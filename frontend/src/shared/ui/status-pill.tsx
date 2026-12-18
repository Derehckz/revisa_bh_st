import { statusClasses } from "@/shared/lib/status-tone";
import { cn } from "@/shared/lib/utils";

/** Etiqueta compacta de estado; el color sale del mapa único de `status-tone`. */
export function StatusPill({ value, status, className }: { value: string; status: string | null | undefined; className?: string }) {
  return (
    <span
      className={cn(
        "inline-block max-w-[180px] truncate rounded-md px-1.5 py-0.5 text-2xs font-semibold",
        statusClasses(status),
        className
      )}
      title={value}
    >
      {value}
    </span>
  );
}
