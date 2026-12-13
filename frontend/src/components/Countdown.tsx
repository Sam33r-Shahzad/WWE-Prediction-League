import { useEffect, useRef, useState } from "react";

interface Props {
  /** Target instant (ISO). */
  target: string;
  /** ms offset from the client clock to the server clock. */
  offset: number;
  onExpire?: () => void;
}

const UNITS = [
  ["days", 86_400_000],
  ["hrs", 3_600_000],
  ["min", 60_000],
  ["sec", 1_000],
] as const;

export function Countdown({ target, offset, onExpire }: Props) {
  const targetMs = Date.parse(target);
  const remaining = () => Math.max(0, targetMs - (Date.now() + offset));
  const [left, setLeft] = useState(remaining);
  const fired = useRef(false);
  const onExpireRef = useRef(onExpire);
  onExpireRef.current = onExpire;

  useEffect(() => {
    fired.current = false;
    const tick = () => {
      const r = remaining();
      setLeft(r);
      if (r <= 0 && !fired.current) {
        fired.current = true;
        onExpireRef.current?.();
      }
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [targetMs, offset]); // eslint-disable-line react-hooks/exhaustive-deps

  if (left <= 0) return <div className="countdown countdown--done">Bell time — picks are locked</div>;

  let rest = left;
  const parts = UNITS.map(([label, size]) => {
    const value = Math.floor(rest / size);
    rest -= value * size;
    return { label, value };
  });

  return (
    <div className="countdown" role="timer" aria-label="Time until picks lock">
      {parts.map(({ label, value }) => (
        <div className="countdown__unit" key={label}>
          <span className="countdown__value">{String(value).padStart(2, "0")}</span>
          <span className="countdown__label">{label}</span>
        </div>
      ))}
    </div>
  );
}
