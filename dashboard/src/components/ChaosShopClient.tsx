"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  CreditCard,
  Flame,
  Headphones,
  Radio,
  RefreshCw,
  Search,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Speaker,
  Volume2,
} from "lucide-react";
import type { ChaosState } from "@/types/veriflow";

interface ProductItem {
  slug: string;
  index: number;
  name: string;
  category: string;
  price: number;
  rating: string;
  tagline: string;
  cleanBtnId: string;
  icon: "headphones" | "speaker" | "dac" | "radio";
}

const PRODUCTS: ProductItem[] = [
  {
    slug: "aeropulse-anc",
    index: 1,
    name: "AeroPulse ANC Wireless Headphones",
    category: "wireless headphones audio",
    price: 249,
    rating: "4.9",
    tagline: "Adaptive hybrid ANC, 48h battery, lossless USB-C & multipoint Bluetooth 5.4.",
    cleanBtnId: "btn-add-cart-headphones-1",
    icon: "headphones",
  },
  {
    slug: "studiomax-pro",
    index: 2,
    name: "StudioMax Open-Back Wireless Headphones",
    category: "wireless headphones studio",
    price: 329,
    rating: "4.8",
    tagline: "Planar magnetic drivers with ultra-low latency 2.4GHz studio wireless link.",
    cleanBtnId: "btn-add-cart-headphones-2",
    icon: "headphones",
  },
  {
    slug: "voltdac-amp",
    index: 3,
    name: "VoltDAC Reference Desktop Amplifier",
    category: "dac amplifier desktop",
    price: 189,
    rating: "4.7",
    tagline: "Balanced 4.4mm output stage with 32-bit/768kHz Sabre conversion.",
    cleanBtnId: "btn-add-cart-dac-3",
    icon: "dac",
  },
  {
    slug: "nomad-speaker",
    index: 4,
    name: "Nomad Spatial Bluetooth Speaker",
    category: "bluetooth speaker portable",
    price: 129,
    rating: "4.8",
    tagline: "IP67 rugged anodized enclosure with 360-degree acoustic waveguide.",
    cleanBtnId: "btn-add-cart-speaker-4",
    icon: "speaker",
  },
];

interface Props {
  initialChaosState: ChaosState;
}

export default function ChaosShopClient({ initialChaosState }: Props) {
  const [chaos, setChaos] = useState<ChaosState>(initialChaosState);
  const [isUpdatingChaos, setIsUpdatingChaos] = useState(false);
  const [query, setQuery] = useState("");
  const [cartItems, setCartItems] = useState<Array<{ slug: string; name: string; price: number }>>(
    []
  );
  const [orderConfirmedId, setOrderConfirmedId] = useState<string | null>(null);

  const filteredProducts = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return PRODUCTS;
    return PRODUCTS.filter((item) =>
      `${item.name} ${item.category} ${item.tagline}`.toLowerCase().includes(q)
    );
  }, [query]);

  const seed = chaos.seed || "8f3a";
  const isChaos = chaos.enabled;

  // Dynamic selectors & labels that mutate live when Chaos Toggle is ON
  const searchInputId = isChaos ? `mut_inp_${seed}` : "search-catalog-input";
  const cartBadgeId = isChaos ? `mut_bdg_${seed}` : "cart-badge-count";
  const checkoutBtnId = isChaos ? `mut_chk_${seed}` : "btn-checkout-trigger";
  const orderBannerId = isChaos ? `mut_ord_${seed}` : "order-confirmed-banner";

  async function toggleChaosMode(nextEnabled: boolean, rerollSeed = false) {
    setIsUpdatingChaos(true);
    try {
      const resp = await fetch("/api/chaos-state", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: nextEnabled, rerollSeed }),
      });
      if (resp.ok) {
        const updated = (await resp.json()) as ChaosState;
        setChaos(updated);
      }
    } finally {
      setIsUpdatingChaos(false);
    }
  }

  async function toggleTelemetryGlitch(nextVal: boolean) {
    const resp = await fetch("/api/chaos-state", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ simulateTelemetryGlitch: nextVal }),
    });
    if (resp.ok) {
      setChaos((await resp.json()) as ChaosState);
    }
  }

  function handleAddToCart(product: ProductItem) {
    setCartItems((prev) => [...prev, { slug: product.slug, name: product.name, price: product.price }]);
    setOrderConfirmedId(null);

    if (chaos.simulateTelemetryGlitch) {
      console.error(
        `[VoltAudio ChaosError] CartAnalyticsBeaconFailed: Broken selector drift telemetry on item ${product.slug}`
      );
      fetch("/api/chaos-telemetry", { method: "POST" }).catch(() => {});
    }
  }

  function handleCheckout() {
    const orderNum = `VF-${seed.toUpperCase()}-2026`;
    setOrderConfirmedId(orderNum);
  }

  const cartTotal = cartItems.reduce((sum, item) => sum + item.price, 0);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Top Chaos Engineering Control Strip */}
      <div
        className={`border-b transition-colors duration-300 ${
          isChaos
            ? "border-amber-500/50 bg-gradient-to-r from-amber-950/80 via-rose-950/60 to-slate-950"
            : "border-slate-800 bg-slate-900/90"
        }`}
      >
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-3.5">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              aria-label="Back to VeriFlow Command Center"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-300 hover:border-slate-600 hover:text-white"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Command Center
            </Link>
            <div className="flex items-center gap-2">
              {isChaos ? (
                <Flame className="h-5 w-5 text-amber-400 animate-pulse" />
              ) : (
                <ShieldCheck className="h-5 w-5 text-emerald-400" />
              )}
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold tracking-tight text-white">
                    Break UI Selectors (Chaos Toggle)
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wider ${
                      isChaos
                        ? "bg-amber-500/20 text-amber-300 ring-1 ring-amber-400/40"
                        : "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
                    }`}
                  >
                    {isChaos ? `CHAOS ACTIVE • SEED #${seed}` : "CLEAN BASELINE DOM"}
                  </span>
                </div>
                <p className="text-xs text-slate-400">
                  {isChaos
                    ? "DOM mutated! Element IDs randomized, classes shifted, and 'Add to Cart' renamed to 'Buy Now'."
                    : "Standard production selectors active. Flip ON to break saved CSS/ID locators live on stage."}
                </p>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/90 px-3 py-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={chaos.simulateTelemetryGlitch}
                onChange={(e) => toggleTelemetryGlitch(e.target.checked)}
                aria-label="Inject 502 network and console error on cart click"
                className="h-3.5 w-3.5 rounded border-slate-600 bg-slate-800 text-amber-500"
              />
              Inject 502 + Console Error
            </label>

            {isChaos && (
              <button
                type="button"
                onClick={() => toggleChaosMode(true, true)}
                disabled={isUpdatingChaos}
                aria-label="Re-randomize broken DOM selector IDs"
                className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-medium text-amber-200 hover:bg-amber-500/20"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${isUpdatingChaos ? "animate-spin" : ""}`} />
                Re-Roll IDs
              </button>
            )}

            <button
              type="button"
              role="switch"
              aria-checked={isChaos}
              aria-label="Toggle UI Chaos Mode"
              disabled={isUpdatingChaos}
              onClick={() => toggleChaosMode(!isChaos)}
              className={`relative inline-flex h-8 w-16 items-center rounded-full border transition-all duration-200 focus:outline-none ${
                isChaos
                  ? "border-amber-400 bg-amber-500 shadow-[0_0_20px_rgba(245,158,11,0.45)]"
                  : "border-slate-700 bg-slate-800"
              }`}
            >
              <span
                className={`inline-block h-6 w-6 transform rounded-full bg-white shadow transition-transform duration-200 ${
                  isChaos ? "translate-x-8" : "translate-x-1"
                }`}
              />
            </button>
          </div>
        </div>

        {/* Live Selector Mutation Inspector Strip */}
        {isChaos && (
          <div className="border-t border-amber-500/20 bg-slate-950/70 px-6 py-2">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-1 font-mono text-[11px]">
              <span className="inline-flex items-center gap-1 font-sans font-semibold text-amber-300">
                <AlertTriangle className="h-3.5 w-3.5" />
                Live DOM Mutations:
              </span>
              <span>
                <s className="text-rose-400">#search-catalog-input</s> →{" "}
                <strong className="text-emerald-300">#{searchInputId}</strong>
              </span>
              <span>
                <s className="text-rose-400">#btn-add-cart-headphones-1 (&quot;Add to Cart&quot;)</s>{" "}
                → <strong className="text-emerald-300">#mut_cta_{seed}_1 (&quot;Buy Now&quot;)</strong>
              </span>
              <span>
                <s className="text-rose-400">#cart-badge-count</s> →{" "}
                <strong className="text-emerald-300">#{cartBadgeId}</strong>
              </span>
              <span>
                <s className="text-rose-400">#btn-checkout-trigger</s> →{" "}
                <strong className="text-emerald-300">#{checkoutBtnId}</strong>
              </span>
            </div>
          </div>
        )}
      </div>

      {/* Storefront Header */}
      <header
        role="banner"
        className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 border-b border-slate-800/80 px-6 py-5"
      >
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-400 text-slate-950 shadow-lg">
            <Volume2 className="h-5 w-5 stroke-[2.4]" />
          </div>
          <div>
            <span className="text-lg font-bold tracking-tight text-white">VoltAudio</span>
            <span className="ml-2 rounded bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-slate-400">
              Demo Storefront
            </span>
          </div>
        </div>

        {/* Search Input */}
        <div className={`relative flex-1 max-w-md ${isChaos ? "pl-2" : ""}`}>
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            id={searchInputId}
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search store catalog"
            placeholder={
              isChaos
                ? "Find audio gear & headphones..."
                : "Search products (e.g. wireless headphones)..."
            }
            className={`w-full rounded-xl border bg-slate-900/90 py-2.5 pl-10 pr-4 text-sm text-white placeholder-slate-400 outline-none transition ${
              isChaos
                ? "border-amber-500/40 focus:border-amber-400"
                : "border-slate-700 focus:border-cyan-400"
            }`}
          />
        </div>

        {/* Cart Pill + Checkout Button */}
        <div className="flex items-center gap-3">
          <div className="inline-flex items-center gap-2.5 rounded-xl border border-slate-800 bg-slate-900 px-3.5 py-2">
            <ShoppingBag className="h-4 w-4 text-cyan-400" />
            <span className="text-xs font-medium text-slate-300">Cart</span>
            <span
              id={cartBadgeId}
              role="status"
              aria-live="polite"
              aria-label="Cart badge"
              className={`inline-flex min-w-[26px] items-center justify-center rounded-full px-2 py-0.5 text-xs font-bold ${
                cartItems.length > 0
                  ? "bg-emerald-500 text-slate-950"
                  : "bg-slate-800 text-slate-300"
              }`}
            >
              {cartItems.length}
            </span>
            {cartTotal > 0 && (
              <span className="text-xs font-semibold text-slate-300">${cartTotal}</span>
            )}
          </div>

          <button
            id={checkoutBtnId}
            type="button"
            onClick={handleCheckout}
            aria-label="Proceed to checkout"
            className={`inline-flex items-center gap-2 rounded-xl font-semibold text-sm transition ${
              isChaos
                ? "bg-gradient-to-r from-amber-500 to-orange-500 px-5 py-2.5 text-slate-950 hover:from-amber-400 hover:to-orange-400"
                : "bg-cyan-500 px-4 py-2 text-slate-950 hover:bg-cyan-400"
            }`}
          >
            <CreditCard className="h-4 w-4" />
            {isChaos ? "Complete Purchase" : "Checkout"}
          </button>
        </div>
      </header>

      {/* Order Confirmation Banner */}
      <main role="main" className="mx-auto max-w-6xl px-6 py-8">
        {orderConfirmedId && (
          <div
            id={orderBannerId}
            role="status"
            aria-live="polite"
            aria-label="Order confirmation status"
            className="mb-8 flex items-center justify-between rounded-2xl border border-emerald-500/40 bg-emerald-950/40 px-6 py-4 text-emerald-200 shadow-lg"
          >
            <div className="flex items-center gap-3">
              <CheckCircle2 className="h-6 w-6 text-emerald-400" />
              <div>
                <p className="text-base font-bold text-white">
                  Order Confirmed — #{orderConfirmedId}
                </p>
                <p className="text-xs text-emerald-300/90">
                  Dispatched {cartItems.length || 1} item(s) • Express Insured Shipping
                </p>
              </div>
            </div>
            <span className="rounded-lg bg-emerald-500/20 px-3 py-1 font-mono text-xs font-semibold text-emerald-300">
              PAID ${cartTotal || 249}
            </span>
          </div>
        )}

        <div className="mb-6 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-white">
              Reference Audio Hardware
            </h1>
            <p className="text-sm text-slate-400">
              Showing {filteredProducts.length} of {PRODUCTS.length} studio-grade products
              {query ? ` matching "${query}"` : ""}
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-800 bg-slate-900/70 px-3 py-1 text-xs text-slate-400">
            <Sparkles className="h-3.5 w-3.5 text-cyan-400" />
            VeriFlow E2E Target Ready
          </span>
        </div>

        {/* Product Grid */}
        <div
          className={`grid grid-cols-1 gap-6 md:grid-cols-2 ${
            isChaos ? "gap-7 pt-1" : ""
          }`}
        >
          {filteredProducts.map((product) => {
            const btnId = isChaos
              ? `mut_cta_${seed}_${product.index}`
              : product.cleanBtnId;

            return (
              <article
                key={product.slug}
                className={`flex flex-col justify-between rounded-2xl border p-6 transition ${
                  isChaos
                    ? "border-amber-500/25 bg-slate-900/75 shadow-[0_0_25px_rgba(245,158,11,0.05)]"
                    : "border-slate-800 bg-slate-900/60 hover:border-slate-700"
                }`}
              >
                <div>
                  <div className="mb-4 flex items-start justify-between gap-4">
                    <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-800/90 text-cyan-400">
                      {product.icon === "headphones" && <Headphones className="h-6 w-6" />}
                      {product.icon === "speaker" && <Speaker className="h-6 w-6" />}
                      {product.icon === "dac" && <Radio className="h-6 w-6" />}
                    </div>
                    <span className="rounded-lg bg-slate-800 px-2.5 py-1 font-mono text-xs text-slate-300">
                      ★ {product.rating}
                    </span>
                  </div>

                  <h2 className="text-lg font-semibold text-white">{product.name}</h2>
                  <p className="mt-1.5 text-sm leading-relaxed text-slate-400">
                    {product.tagline}
                  </p>
                </div>

                <div className="mt-6 flex items-center justify-between border-t border-slate-800/80 pt-4">
                  <div>
                    <span className="text-xl font-bold text-white">${product.price}</span>
                    <span className="ml-2 font-mono text-[11px] text-slate-500">#{btnId}</span>
                  </div>

                  <button
                    id={btnId}
                    type="button"
                    onClick={() => handleAddToCart(product)}
                    aria-label={`Add ${product.name} to cart`}
                    className={`inline-flex items-center gap-2 rounded-xl font-semibold text-sm transition ${
                      isChaos
                        ? "bg-amber-400 px-5 py-2.5 text-slate-950 hover:bg-amber-300"
                        : "bg-indigo-500 px-4 py-2 text-white hover:bg-indigo-400"
                    }`}
                  >
                    <ShoppingBag className="h-4 w-4" />
                    {isChaos ? "Buy Now" : "Add to Cart"}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      </main>
    </div>
  );
}
