/* Regla 7.4: medir la prosa sin introducir contención en su composición. */
(function (host) {
  function initProseLayout(document, view) {
    const selector = 'p, dd, blockquote';
    const excluded = 'nav, button, table, pre, code, [popover], [role="button"], [role="alert"], [role="status"], .toast, .notification, .alert, .eyebrow, .overline, .kicker, .document-type';
    const tracked = new Set();
    const initialAlignments = new Map();
    // Layout reads (width) are collected first and style writes applied
    // afterwards, so a refresh forces at most one layout pass instead of one
    // per paragraph.
    function measure(element) {
      if (!element.isConnected || element.closest(excluded)) return null;
      return element.getBoundingClientRect().width;
    }
    function apply(element, width, rem) {
      const alignment = width >= 40 * rem ? 'justify' : 'start';
      if (!initialAlignments.has(element)) initialAlignments.set(element, {
        value:element.style.getPropertyValue('text-align'),
        priority:element.style.getPropertyPriority ? element.style.getPropertyPriority('text-align') : ''
      });
      if (element.style.getPropertyValue('--text-align-reading') !== alignment) element.style.setProperty('--text-align-reading', alignment);
      if (element.style.getPropertyValue('text-align') !== alignment) element.style.setProperty('text-align', alignment);
    }
    function updateAll(elements) {
      const rem = parseFloat(view.getComputedStyle(document.documentElement).fontSize);
      const widths = elements.map(measure);
      elements.forEach(function (element, index) {
        if (widths[index] !== null) apply(element, widths[index], rem);
      });
    }
    const resize = new view.ResizeObserver(function (entries) {
      updateAll(entries.map(function (entry) { return entry.target; }));
    });
    function refresh() {
      cancelScheduled();
      for (const element of tracked) {
        if (!element.isConnected) { resize.unobserve(element); tracked.delete(element); }
      }
      const elements = [];
      for (const element of document.querySelectorAll(selector)) {
        if (!element.isConnected) continue;
        if (!tracked.has(element)) { tracked.add(element); resize.observe(element); }
        elements.push(element);
      }
      updateAll(elements);
    }
    // DOM mutations arrive in bursts (htmx swaps, filters, icon rendering):
    // coalesce them into a single refresh per animation frame.
    let scheduled = null;
    const raf = view.requestAnimationFrame ? view.requestAnimationFrame.bind(view) : function (cb) { return view.setTimeout(cb, 16); };
    const caf = view.cancelAnimationFrame ? view.cancelAnimationFrame.bind(view) : view.clearTimeout.bind(view);
    function cancelScheduled() {
      if (scheduled !== null) { caf(scheduled); scheduled = null; }
    }
    function scheduleRefresh() {
      if (scheduled === null) scheduled = raf(function () { scheduled = null; refresh(); });
    }
    const mutation = new view.MutationObserver(scheduleRefresh);
    mutation.observe(document.documentElement, { childList:true, subtree:true });
    view.addEventListener('resize',scheduleRefresh);
    view.addEventListener('load',scheduleRefresh,{once:true});
    refresh();
    function destroy() {
      cancelScheduled();
      resize.disconnect(); mutation.disconnect();
      view.removeEventListener('resize',scheduleRefresh);
      view.removeEventListener('load',scheduleRefresh);
      for (const element of tracked) {
        element.style.removeProperty('--text-align-reading');
        const initial = initialAlignments.get(element);
        if (initial?.value) element.style.setProperty('text-align', initial.value, initial.priority);
        else element.style.removeProperty('text-align');
      }
      initialAlignments.clear();
      tracked.clear();
    }
    return {refresh,destroy};
  }
  function start() {
    if (host.DevBrainProseLayout || !host.ResizeObserver) return;
    host.DevBrainProseLayout = initProseLayout(host.document,host);
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = {initProseLayout,start};
  if (host.document) {
    if (host.document.readyState === 'loading') host.document.addEventListener('DOMContentLoaded',start,{once:true});
    else start();
  }
})(globalThis);
