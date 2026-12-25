/** A part of a page, titled with the reader's question. The note sits beside it where there is room. */
export function Section({
  id,
  title,
  note,
  action,
  children,
}: {
  id: string;
  title: string;
  note?: React.ReactNode;
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section id={id} className="section" aria-labelledby={`${id}-title`}>
      <div className="section-head">
        <h2 id={`${id}-title`}>{title}</h2>
        {action}
      </div>
      {note && <div className="note">{note}</div>}
      <div className="section-body">{children}</div>
    </section>
  );
}
