import { useEffect, useMemo, useState } from "react";
import type { Period } from "@/shared/api/types";
import {
  defaultOperationPeriodKey,
  periodKey,
  resolveOperationPeriod,
} from "@/shared/lib/default-period";

/** Período elegido en la página: conserva la selección mientras exista; si no, el mes más reciente. */
export function useSelectedPeriod(periods: Period[] | undefined) {
  const [selectedKey, setSelectedKey] = useState("");

  useEffect(() => {
    if (!periods?.length) return;
    setSelectedKey((prev) =>
      periods.some((p) => periodKey(p.year, p.month_name) === prev)
        ? prev
        : defaultOperationPeriodKey(periods) || ""
    );
  }, [periods]);

  const selectedPeriod = useMemo(
    () => resolveOperationPeriod(periods ?? [], selectedKey),
    [periods, selectedKey]
  );

  return { selectedKey, setSelectedKey, selectedPeriod };
}
