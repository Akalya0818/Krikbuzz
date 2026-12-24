import { Badge } from "../ui/Badge";
import { AlertIcon, ClockIcon, RefreshIcon, SignalIcon } from "../ui/Icons";
import type { WsConnectionState } from "../../types/match";

export interface ConnectionStatusBadgeProps {
  state: WsConnectionState;
}

export function ConnectionStatusBadge({ state }: ConnectionStatusBadgeProps) {
  let content;
  switch (state) {
    case "connected":
      content = (
        <Badge variant="success" icon={<SignalIcon className="h-3.5 w-3.5" />}>
          Stream Connected
        </Badge>
      );
      break;
    case "connecting":
      content = (
        <Badge variant="upcoming" icon={<ClockIcon className="h-3.5 w-3.5" />}>
          Connecting
        </Badge>
      );
      break;
    case "reconnecting":
      content = (
        <Badge variant="warning" icon={<RefreshIcon className="h-3.5 w-3.5 animate-spin" />}>
          Reconnecting
        </Badge>
      );
      break;
    case "resynchronizing":
      content = (
        <Badge variant="warning" icon={<RefreshIcon className="h-3.5 w-3.5 animate-spin" />}>
          Resynchronizing
        </Badge>
      );
      break;
    case "disconnected":
      content = (
        <Badge variant="error" icon={<AlertIcon className="h-3.5 w-3.5" />}>
          Disconnected
        </Badge>
      );
      break;
  }

  return (
    <span role="status" aria-live="polite" className="inline-flex">
      {content}
    </span>
  );
}
