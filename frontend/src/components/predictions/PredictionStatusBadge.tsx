import type { PredictionStatus } from "../../types/engagement";
import { Badge } from "../ui/Badge";
import { AlertIcon, CheckCircleIcon, ClockIcon } from "../ui/Icons";

export interface PredictionStatusBadgeProps {
  status: PredictionStatus;
}

export function PredictionStatusBadge({ status }: PredictionStatusBadgeProps) {
  if (status === "settled") {
    return (
      <Badge variant="success" icon={<CheckCircleIcon className="h-3.5 w-3.5" />}>
        Settled
      </Badge>
    );
  }
  if (status === "void") {
    return (
      <Badge variant="completed" icon={<AlertIcon className="h-3.5 w-3.5" />}>
        Void
      </Badge>
    );
  }
  return (
    <Badge variant="warning" icon={<ClockIcon className="h-3.5 w-3.5" />}>
      Pending
    </Badge>
  );
}
