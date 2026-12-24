import { Badge } from "../ui/Badge";
import { CheckCircleIcon, ClockIcon, SignalIcon } from "../ui/Icons";

export type MatchLifecycleStatus = "live" | "upcoming" | "completed";

export interface MatchStatusBadgeProps {
  status: MatchLifecycleStatus;
}

export function MatchStatusBadge({ status }: MatchStatusBadgeProps) {
  if (status === "live") {
    return (
      <Badge variant="live" icon={<SignalIcon className="h-3.5 w-3.5" />}>
        Live
      </Badge>
    );
  }
  if (status === "upcoming") {
    return (
      <Badge variant="upcoming" icon={<ClockIcon className="h-3.5 w-3.5" />}>
        Upcoming
      </Badge>
    );
  }
  return (
    <Badge variant="completed" icon={<CheckCircleIcon className="h-3.5 w-3.5" />}>
      Completed
    </Badge>
  );
}
