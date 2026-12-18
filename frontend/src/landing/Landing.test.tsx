import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import Landing from "./Landing";
import { canUseWebGL } from "./Hero3D";
import { INDUSTRIES, JOURNEY, WORKSPACE_TABS } from "./solutions";

afterEach(cleanup);

describe("Landing", () => {
  it("renders the hero, CTA to the workspace and all sections", () => {
    render(<Landing />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/business co.pilot/i);
    const ctas = screen.getAllByRole("link", { name: /workspace/i });
    expect(ctas.length).toBeGreaterThanOrEqual(2);
    ctas.forEach((a) => expect(a).toHaveAttribute("href", "/app"));
    for (const id of ["features", "how", "architecture", "new", "sales", "strategy", "ai", "automation", "music", "vision", "science", "journey", "solutions", "backoffice", "anywhere", "platform", "deploy", "tools", "usecases", "cyber", "security", "faq"]) {
      expect(document.getElementById(id)).not.toBeNull();
    }
  });

  it("nav links point at sections that exist", () => {
    render(<Landing />);
    const nav = screen.getByRole("navigation", { name: "Sections" });
    for (const a of Array.from(nav.querySelectorAll("a"))) {
      const id = a.getAttribute("href")!.slice(1);
      expect(document.getElementById(id), id).not.toBeNull();
    }
  });

  it("advertises the right tool count, and the groups add up to it", () => {
    render(<Landing />);
    expect(screen.getByRole("heading", { name: "128 tools, one assistant" })).toBeInTheDocument();
    const listed = Array.from(document.querySelectorAll(".tool-group li")).length;
    expect(listed).toBe(128);
  });

  it("gives screen readers the 3D carousel as a plain list", () => {
    render(<Landing />);
    expect(screen.getByText(/Audio analyzer: LUFS, true peak/)).toBeInTheDocument();
    expect(screen.getByText(/Receipt scanner: Line items, tax and totals/)).toBeInTheDocument();
    expect(screen.getByText(/Molecular calculator: Formula, molar mass/)).toBeInTheDocument();
  });

  it("flip cards toggle with keyboard/tap and expose state", async () => {
    render(<Landing />);
    const card = screen.getByRole("button", { name: /Founders & CEOs/ });
    expect(card).toHaveAttribute("aria-pressed", "false");
    card.click();
    expect(await screen.findByRole("button", { name: /Founders & CEOs: show summary/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("gives screen readers the full rotating-word list", () => {
    render(<Landing />);
    expect(screen.getByText(/cash runway, which leads to call first, next quarter's revenue/)).toBeInTheDocument();
  });

  it("lifecycle tabs switch the panel by click and arrow keys", () => {
    render(<Landing />);
    const tabs = screen.getAllByRole("tab", { name: /Discover|Win|Deliver|Get paid|Grow|Protect/ });
    expect(tabs).toHaveLength(JOURNEY.length);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    const panel = () => document.getElementById("loop-panel")!;
    expect(panel()).toHaveTextContent(JOURNEY[0].title);
    fireEvent.click(tabs[3]);
    expect(tabs[3]).toHaveAttribute("aria-selected", "true");
    expect(panel()).toHaveTextContent(JOURNEY[3].title);
    fireEvent.keyDown(tabs[3], { key: "ArrowRight" });
    expect(tabs[4]).toHaveAttribute("aria-selected", "true");
    expect(tabs[4]).toHaveFocus();
    fireEvent.keyDown(tabs[4], { key: "End" });
    expect(panel()).toHaveTextContent(JOURNEY[JOURNEY.length - 1].title);
  });

  it("industry picker shows each industry's tools and first week", () => {
    render(<Landing />);
    const list = screen.getByRole("tablist", { name: "Industries" });
    const tab = within(list).getByRole("tab", { name: /Life sciences & labs/ });
    fireEvent.click(tab);
    const panel = document.getElementById("ind-panel")!;
    expect(panel).toHaveTextContent("Clinical trial planner");
    expect(panel).toHaveTextContent(INDUSTRIES.find((i) => i.id === "labs")!.week[0]);
  });

  it("lifecycle and industry tools are real tools and their tabs are real tabs", () => {
    render(<Landing />);
    const listed = new Set(Array.from(document.querySelectorAll(".tool-group li")).map((li) => li.textContent));
    for (const item of [...JOURNEY, ...INDUSTRIES]) {
      for (const t of item.tools) expect(listed.has(t), `${item.id}: ${t}`).toBe(true);
      for (const tab of item.tabs) expect(WORKSPACE_TABS, `${item.id}: ${tab}`).toContain(tab);
    }
  });

  it("products menu opens and closes on Escape", () => {
    render(<Landing />);
    const menu = document.querySelector<HTMLDetailsElement>(".nav-menu")!;
    fireEvent.click(within(menu).getByText("Products"));
    menu.open = true;
    fireEvent.keyDown(document, { key: "Escape" });
    expect(menu.open).toBe(false);
  });

  it("falls back to 2D visuals when WebGL is unavailable", () => {
    expect(canUseWebGL()).toBe(false); // jsdom has no WebGL
    const { container } = render(<Landing />);
    expect(container.querySelector(".hero3d.fallback .orb-fallback")).not.toBeNull();
    expect(container.querySelector(".scape3d.fallback .scape-fallback")).not.toBeNull();
    expect(container.querySelector(".shield3d.fallback .shield-fallback")).not.toBeNull();
    expect(container.querySelector(".funnel3d.fallback .funnel-fallback")).not.toBeNull();
  });

  it("labels the illustrative animations for assistive tech", () => {
    render(<Landing />);
    expect(screen.getByRole("img", { name: /Automation flow/ })).toBeInTheDocument();
    expect(screen.getByLabelText(/suspicious email being scanned/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Anomaly detection illustration/)).toBeInTheDocument();
    for (const name of [/Cohort retention illustration/, /NPS illustration/, /Project risk illustration/, /Market sizing illustration/, /Carbon footprint illustration/, /Contract scanner illustration/, /Audio analyzer illustration/, /Royalty splits illustration/, /Visual inspection illustration/, /Molecular calculator illustration/, /Survival analysis illustration/, /Solar PV designer illustration/, /13-week cash flow illustration/, /Receivables illustration/, /Delivery route illustration/, /Risk register illustration/, /Phone line illustration/]) {
      expect(screen.getByRole("img", { name })).toBeInTheDocument();
    }
  });
});
