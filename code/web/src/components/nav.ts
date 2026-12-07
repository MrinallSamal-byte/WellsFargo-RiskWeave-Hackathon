import type React from "react";
import { Activity, BarChart3, Building2, LayoutDashboard, BookOpenCheck, Database, GitBranch, Info, Radio, ScrollText, ShieldCheck, UserCheck } from "lucide-react";

export type NavItem = {
  to: string;
  label: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
  end?: boolean;
  group: "Monitor" | "Investigate" | "Govern";
};

export const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Dashboard", description: "The overall picture in charts", icon: LayoutDashboard, end: true, group: "Monitor" },
  { to: "/radar", label: "Risk Radar", description: "Live insights ranked by urgency", icon: Activity, group: "Monitor" },
  { to: "/signals", label: "Signals", description: "Records, telemetry, quarantine and live injection", icon: Radio, group: "Monitor" },
  { to: "/data-health", label: "Data Health", description: "Feed silence, latency and late arrivals", icon: Database, group: "Monitor" },
  { to: "/graph", label: "Knowledge Graph", description: "Explore entities, links and blast radius", icon: GitBranch, group: "Investigate" },
  { to: "/entities", label: "Entities (360°)", description: "All risks, controls, signals and blast radius per asset", icon: Building2, group: "Investigate" },
  { to: "/controls", label: "Controls", description: "Control assurance posture and coverage gaps", icon: ShieldCheck, group: "Investigate" },
  { to: "/playbooks", label: "Playbooks", description: "Risk categories, owners and action plans", icon: BookOpenCheck, group: "Investigate" },
  { to: "/oversight", label: "Human oversight", description: "Thresholds, gates, response SLAs and roles", icon: UserCheck, group: "Govern" },
  { to: "/audit", label: "Audit Trail", description: "Hash-chained, append-only governance log", icon: ScrollText, group: "Govern" },
  { to: "/evaluation", label: "Evaluation", description: "Benchmark verdicts versus simple baselines", icon: BarChart3, group: "Govern" },
  { to: "/about", label: "How it works", description: "Method, safeguards and runtime configuration", icon: Info, group: "Govern" },
];
