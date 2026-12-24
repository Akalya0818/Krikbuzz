import { Badge } from "../ui/Badge";
import { AlertIcon, ClockIcon, RefreshIcon, SignalIcon } from "../ui/Icons";
import type { WsConnectionState } from "../../types/match";

export interface ConnectionStatusBadgeProps {
  state: WsConnectionState;
}

export function ConnectionStatusBadge({ state }: ConnectionStatusBadgeProps) {
  switch (state) {
    case "connected":
      return (
        <Badge variant="success" icon={<SignalIcon className="h-3.5 w-3.5" />}>
          Stream Connected
        </Badge>
      );
    case "connecting":
      return (
        <Badge variant="upcoming" icon={<ClockIcon className="h-3.5 w-3.5" />}>
          Connecting
        </Badge>
      );
    case "reconnecting":
      return (
        <Badge variant="warning" icon={<RefreshIcon className="h-3.5 w-3.5 animate-spin" />}>
          Reconnecting
        </Badge>
      );
    case "resynchronizing":
      return (
        <Badge variant="warning" icon={<RefreshIcon className="h-3.5 w-3.5 animate-spin" />}>
          Resynchronizing
        </Badge>
      );
    case "disconnected":
      return (
        <Badge variant="error" icon={<AlertIcon className="h-3.5 w-3.5" />}>
          Disconnected
        </Badge>
      );
  }
}
