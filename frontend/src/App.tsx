import React, { useEffect, useState } from "react";
import {
  Activity,
  ArrowLeftRight,
  BookOpenCheck,
  Boxes,
  Clock,
  Cpu,
  HeartPulse,
  LayoutDashboard,
  Menu,
  ShoppingCart,
  TrendingUp,
  UserCheck,
  X,
} from "lucide-react";
import { api } from "./api/client";
import { CommandCenterView, type NavSection } from "./views/CommandCenterView";
import { DigitalTwinView } from "./views/DigitalTwinView";
import { ExpiryView } from "./views/ExpiryView";
import { ForecastsView } from "./views/ForecastsView";
import { InventoryView } from "./views/InventoryView";
import { ProcurementView } from "./views/ProcurementView";
import { RedistributionView } from "./views/RedistributionView";
import { XaiAuditView } from "./views/XaiAuditView";

const NAV_ITEMS: Array<{
  id: NavSection;
  label: string;
  subtitle: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "command-center", label: "Command Center", subtitle: "KPIs & Topology", icon: LayoutDashboard },
  { id: "inventory", label: "Inventory Intelligence", subtitle: "Batches & Lineage", icon: Boxes },
  { id: "forecasts", label: "Predictive Stockouts", subtitle: "Backtest & Horizon", icon: TrendingUp },
  { id: "expiry", label: "Expiry Rescue", subtitle: "FEFO & Matches", icon: Clock },
  { id: "redistribution", label: "Smart Redistribution", subtitle: "MILP & Approvals", icon: ArrowLeftRight },
  { id: "digital-twin", label: "Digital Twin", subtitle: "3-Arm Simulator", icon: Cpu },
  { id: "procurement", label: "Procurement", subtitle: "Net-Deficit POs", icon: ShoppingCart },
  { id: "xai", label: "Explainable AI & Audit", subtitle: "Cards & Logs", icon: BookOpenCheck },
];

export function App() {
  const [section, setSection] = useState<NavSection>("command-center");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [operatorName, setOperatorName] = useState("Dr. A. Nair");
  const [apiStatus, setApiStatus] = useState<"checking" | "healthy" | "offline">("checking");

  useEffect(() => {
    let mounted = true;
    const check = async () => {
      try {
        const res = await api.getHealth();
        if (mounted) {
          setApiStatus(res.status === "healthy" ? "healthy" : "offline");
        }
      } catch {
        if (mounted) setApiStatus("offline");
      }
    };
    void check();
    const timer = window.setInterval(() => void check(), 30000);
    return () => {
      mounted = false;
      window.clearInterval(timer);
    };
  }, []);

  const selectSection = (next: NavSection) => {
    setSection(next);
    setMobileMenuOpen(false);
  };

  return (
    <div className="min-h-screen bg-[#f4f7fb] text-slate-900">
      {/* Top Safety & Status Bar */}
      <header className="sticky top-0 z-30 border-b border-navy-800 bg-navy-900 text-white shadow-sm">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen((v) => !v)}
              aria-label="Toggle navigation"
              className="rounded-lg border border-navy-700 p-1.5 text-teal-300 hover:bg-navy-800 lg:hidden"
            >
              {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-600 shadow-inner">
              <HeartPulse className="h-5 w-5 text-white" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-base font-bold tracking-tight">MediSupply AI</span>
                <span className="hidden rounded-full border border-teal-500/40 bg-teal-500/15 px-2 py-0.5 text-[10px] font-semibold tracking-wider text-teal-200 uppercase sm:inline-block">
                  Synthetic Demo Mode
                </span>
              </div>
              <p className="hidden text-[11px] text-slate-300 sm:block">
                Predictive Medicine Rescue & Safety-Constrained Supply Intelligence
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="hidden items-center gap-1.5 rounded-lg border border-navy-700 bg-navy-800 px-2.5 py-1.5 text-xs sm:flex">
              <UserCheck className="h-3.5 w-3.5 text-teal-400" />
              <span className="text-slate-300">Operator:</span>
              <input
                type="text"
                value={operatorName}
                onChange={(e) => setOperatorName(e.target.value)}
                aria-label="Operator Name"
                className="w-28 bg-transparent font-semibold text-white focus:outline-none"
              />
            </div>

            <div
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold ${
                apiStatus === "healthy"
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
                  : apiStatus === "checking"
                    ? "border-slate-500/40 bg-slate-500/15 text-slate-200"
                    : "border-rose-500/50 bg-rose-500/20 text-rose-200"
              }`}
            >
              <Activity className="h-3.5 w-3.5" />
              <span>
                {apiStatus === "healthy"
                  ? "API Healthy"
                  : apiStatus === "checking"
                    ? "Checking API..."
                    : "API Offline"}
              </span>
            </div>
          </div>
        </div>
      </header>

      <div className="mx-auto flex max-w-[1440px] gap-6 px-4 py-6 sm:px-6">
        {/* Desktop Sidebar */}
        <aside className="hidden w-64 shrink-0 lg:block">
          <nav className="sticky top-20 space-y-1.5 rounded-2xl border border-slate-200 bg-white p-3 shadow-xs">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = section === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => selectSection(item.id)}
                  className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition ${
                    active
                      ? "bg-navy-900 text-white shadow-xs"
                      : "text-slate-700 hover:bg-slate-50 hover:text-navy-900"
                  }`}
                >
                  <Icon
                    className={`h-4 w-4 shrink-0 ${active ? "text-teal-400" : "text-slate-400"}`}
                  />
                  <div className="min-w-0">
                    <div className="truncate text-xs font-bold">{item.label}</div>
                    <div
                      className={`truncate text-[10px] ${
                        active ? "text-slate-300" : "text-slate-500"
                      }`}
                    >
                      {item.subtitle}
                    </div>
                  </div>
                </button>
              );
            })}

            <div className="mt-4 rounded-xl border border-teal-100 bg-teal-50/70 p-3 text-[11px] text-teal-950">
              <div className="font-bold text-teal-900">Safety Governance</div>
              <p className="mt-1 leading-relaxed text-teal-800">
                All transfers & POs require human approval. No clinical substitutions or live patient
                connections.
              </p>
            </div>
          </nav>
        </aside>

        {/* Mobile Nav Drawer */}
        {mobileMenuOpen && (
          <div className="fixed inset-0 z-40 bg-navy-950/60 lg:hidden">
            <div className="h-full w-72 bg-white p-4 shadow-2xl">
              <div className="mb-4 flex items-center justify-between border-b border-slate-100 pb-3">
                <span className="font-bold text-navy-900">Navigation</span>
                <button
                  type="button"
                  onClick={() => setMobileMenuOpen(false)}
                  className="rounded-lg p-1 text-slate-500 hover:bg-slate-100"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="space-y-1">
                {NAV_ITEMS.map((item) => {
                  const Icon = item.icon;
                  const active = section === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => selectSection(item.id)}
                      className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-xs font-semibold ${
                        active ? "bg-navy-900 text-white" : "text-slate-700 hover:bg-slate-100"
                      }`}
                    >
                      <Icon className={`h-4 w-4 ${active ? "text-teal-400" : "text-slate-400"}`} />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {/* Main Workspace */}
        <main className="min-w-0 flex-1">
          {section === "command-center" && <CommandCenterView onNavigate={setSection} />}
          {section === "inventory" && <InventoryView operatorName={operatorName} />}
          {section === "forecasts" && <ForecastsView />}
          {section === "expiry" && <ExpiryView />}
          {section === "redistribution" && <RedistributionView operatorName={operatorName} />}
          {section === "digital-twin" && <DigitalTwinView />}
          {section === "procurement" && <ProcurementView operatorName={operatorName} />}
          {section === "xai" && <XaiAuditView />}
        </main>
      </div>
    </div>
  );
}

export default App;
