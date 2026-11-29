import type { MatterInput } from "./types";
import { formatDate, money } from "./ui";

/** Registry values are context; cited document findings remain separate. */
export function dealDetails(
  matter: MatterInput,
): { label: string; value: string }[] {
  const rows: [string, unknown][] = [
    ["Merchant", matter.merchant.legal_name],
    ["Merchant group", matter.merchant.group],
    ["Segment", matter.merchant.segment],
    ["MCC", matter.merchant.mcc],
    ["Region", matter.merchant.region],
    ["Contracting entity", matter.deal.halden_entity],
    [
      "Estimated annual volume",
      matter.deal.estimated_annual_volume_eur == null
        ? null
        : money(matter.deal.estimated_annual_volume_eur),
    ],
    ["Risk tier", matter.merchant.risk_tier],
    ["Deal stage", matter.deal.deal_stage],
    [
      "Target signature",
      matter.deal.target_signature_date
        ? formatDate(String(matter.deal.target_signature_date))
        : null,
    ],
    ["Account executive", matter.deal.account_executive],
    ["Order form", matter.deal.order_form_status],
  ];
  return rows
    .filter(
      ([, value]) => value !== null && value !== undefined && value !== "",
    )
    .map(([label, value]) => ({ label, value: String(value) }));
}
