import { initials, nameHue } from "../util";

interface Props {
  name: string;
  selected: boolean;
  disabled: boolean;
  /** Set after scoring: true = won, false = lost, undefined = not scored. */
  won?: boolean;
  onSelect?: () => void;
}

export function WrestlerCard({ name, selected, disabled, won, onSelect }: Props) {
  const classes = ["wrestler"];
  if (selected) classes.push("wrestler--selected");
  if (won === true) classes.push("wrestler--winner");
  if (won === false) classes.push("wrestler--loser");

  return (
    <button
      type="button"
      className={classes.join(" ")}
      aria-pressed={selected}
      disabled={disabled}
      onClick={onSelect}
    >
      <span className="wrestler__monogram" style={{ ["--hue" as string]: nameHue(name) }} aria-hidden="true">
        {initials(name)}
      </span>
      <span className="wrestler__name">{name}</span>
      {won === true && <span className="wrestler__badge">Winner</span>}
      {selected && won === undefined && <span className="wrestler__check" aria-hidden="true">✓</span>}
    </button>
  );
}
