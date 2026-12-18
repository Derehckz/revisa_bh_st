import { statusTone } from "@/shared/lib/status-tone";
import { Badge } from "@/shared/ui/badge";
import { EmptyState } from "@/shared/ui/empty-state";
import { TD, TH, Table, TableWrapper } from "@/shared/ui/table";

export type EmailRow = {
  id: number;
  sent_at: string | null;
  tipo_envio: string;
  estado: string;
  to_email: string;
  subject: string | null;
};

export function EmailsTable({ rows, empty }: { rows: EmailRow[]; empty: string }) {
  if (!rows.length) {
    return <EmptyState title="Sin correos" description={empty} />;
  }
  return (
    <TableWrapper>
      <Table>
        <thead>
          <tr>
            <TH>Fecha</TH>
            <TH>Tipo</TH>
            <TH>Estado</TH>
            <TH>Destino</TH>
            <TH>Asunto</TH>
          </tr>
        </thead>
        <tbody>
          {rows.map((mail) => (
            <tr key={mail.id}>
              <TD className="whitespace-nowrap text-xs">
                {mail.sent_at ? new Date(mail.sent_at).toLocaleString("es-CL") : "—"}
              </TD>
              <TD>
                <Badge>{mail.tipo_envio}</Badge>
              </TD>
              <TD>
                <Badge tone={statusTone(mail.estado)}>{mail.estado}</Badge>
              </TD>
              <TD className="max-w-[140px] truncate text-xs" title={mail.to_email}>
                {mail.to_email}
              </TD>
              <TD className="max-w-[220px] truncate text-xs" title={mail.subject || ""}>
                {mail.subject || "—"}
              </TD>
            </tr>
          ))}
        </tbody>
      </Table>
    </TableWrapper>
  );
}
