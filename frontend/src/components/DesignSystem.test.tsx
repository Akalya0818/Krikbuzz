import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MatchStatusBadge } from "./cricket/MatchStatusBadge";
import { OversDisplay } from "./cricket/OversDisplay";
import { ScoreTypography } from "./cricket/ScoreTypography";
import { StatPill } from "./cricket/StatPill";
import { TeamAvatar } from "./cricket/TeamAvatar";
import { Button } from "./ui/Button";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { IconButton } from "./ui/IconButton";
import { LoadingIndicator } from "./ui/LoadingIndicator";

describe("Design system primitives", () => {
  it("handles Button loading and disabled states accessibly", () => {
    const onClick = vi.fn();
    render(
      <Button loading onClick={onClick}>
        Save
      </Button>,
    );
    const btn = screen.getByRole("button", { name: /save/i });
    expect(btn).toBeDisabled();
    expect(btn).toHaveAttribute("aria-busy", "true");
    fireEvent.click(btn);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("renders IconButton with required accessible label", () => {
    render(
      <IconButton label="Refresh view">
        <span>R</span>
      </IconButton>,
    );
    expect(screen.getByRole("button", { name: "Refresh view" })).toBeInTheDocument();
  });

  it("renders EmptyState, ErrorState retry, and LoadingIndicator status role", () => {
    const onRetry = vi.fn();
    render(
      <>
        <EmptyState title="No items" description="Waiting for live data." />
        <ErrorState description="Request failed" onRetry={onRetry} />
        <LoadingIndicator label="Syncing..." />
      </>,
    );
    expect(screen.getByText("No items")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Request failed");
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("status")).toHaveTextContent("Syncing...");
  });

  it("renders cricket visual primitives with text status labels", () => {
    render(
      <>
        <TeamAvatar code="dcs" tone="emerald" />
        <ScoreTypography runs={12} wickets={1} />
        <OversDisplay overs="2.4" />
        <StatPill label="CRR" value="4.50" />
        <MatchStatusBadge status="live" />
        <MatchStatusBadge status="upcoming" />
        <MatchStatusBadge status="completed" />
      </>,
    );
    expect(screen.getByText("DCS")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("2.4")).toBeInTheDocument();
    expect(screen.getByText("4.50")).toBeInTheDocument();
    expect(screen.getByText("Live")).toBeInTheDocument();
    expect(screen.getByText("Upcoming")).toBeInTheDocument();
    expect(screen.getByText("Completed")).toBeInTheDocument();
  });
});
