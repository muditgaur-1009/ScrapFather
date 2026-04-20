"use client";

type Props = {
  title: string;
  italian: string;
  role: string;
  active: boolean;
  done: boolean;
};

export function AgentFamilyCard({ title, italian, role, active, done }: Props) {
  const stateClass = done
    ? "border-goldDim/40 opacity-80"
    : active
    ? "border-gold shadow-gold"
    : "border-goldDim/20 opacity-60";

  const statusLabel = done ? "Done" : active ? "Working" : "Waiting";
  const statusColor = done ? "text-goldDim" : active ? "text-goldBright" : "text-inkDim/60";

  return (
    <div
      className={`flex-1 border bg-paper/80 p-5 transition-all duration-500 ${stateClass}`}
    >
      <p className="font-display text-xs uppercase tracking-[0.3em] text-goldDim">
        {italian}
      </p>
      <h3 className="mt-1 font-display text-xl text-gold">{title}</h3>
      <p className="mt-3 text-sm text-inkDim">{role}</p>
      <p className={`mt-4 text-xs uppercase tracking-widest ${statusColor}`}>
        {statusLabel}
        {active && !done && <span className="ml-1 animate-pulse">...</span>}
      </p>
    </div>
  );
}
