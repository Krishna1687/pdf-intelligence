export function PerformanceDetails({performance: p}) {
  if (!p) return null;
  const seconds = value => value == null ? "—" : `${(value / 1000).toFixed(2)} s`;
  return <details className="performance">
    <summary>Performance · {seconds(p.total_ms)} · {p.route?.replaceAll("_", " ")}</summary>
    <dl>
      {[["Total",seconds(p.total_ms)], ["Route",p.route], ["Mode",p.mode],
        ["Extraction",seconds(p.extraction_ms)], ["Query embedding",seconds(p.embedding_ms)],
        ["Vector retrieval",seconds(p.retrieval_ms)], ["Context resolution",seconds(p.rewrite_ms)],
        ["Generation",seconds(p.generation_ms)], ["First token",seconds(p.ttft_ms)],
        ["First visible text",seconds(p.first_visible_text_ms)],
        ["Tokens / second",p.tokens_per_second?.toFixed(2) ?? "—"],
        ["AI requests",`${p.ai_requests ?? 0} (${p.embedding_requests ?? 0} embedding, ${p.generation_requests ?? 0} generation)`],
        ["Model",p.model || "No generation model"], ["Retrieval cache",p.retrieval_cached ? "Hit" : p.route === "instant_extraction" ? "Not needed" : "Miss"],
        ["Extraction cache",p.extraction_cached ? "Hit" : "Miss"], ["Model load",seconds(p.model_load_ms)],
        ["Prompt evaluation",seconds(p.prompt_eval_ms)], ["Validation",seconds(p.validation_ms)],
        ["Validation result",p.validation_status || "Direct source extraction"],
        ["Retries",p.retry_count ?? 0]].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value ?? "—"}</dd></div>)}
    </dl>
    <p>Citations and exact quotations are checked locally. Citation validity alone does not prove every claim.</p>
  </details>;
}

