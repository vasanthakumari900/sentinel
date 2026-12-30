"use client";

import { useEffect, useRef, useState } from "react";

/**
 * Marks a section visible as soon as it nears or enters the viewport.
 * Performs an immediate bounding-rect check so tall mobile sections and anchor jumps
 * never remain stuck invisible, while honoring prefers-reduced-motion.
 */
export function useScrollReveal<T extends HTMLElement>(threshold = 0.01) {
  const ref = useRef<T | null>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const node = ref.current;
    if (!node) return;

    const alreadyVisible = () => {
      const rect = node.getBoundingClientRect();
      return rect.top < (window.innerHeight || 800) + 120 && rect.bottom > -80;
    };

    if (
      typeof window === "undefined" ||
      typeof IntersectionObserver === "undefined" ||
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ||
      alreadyVisible()
    ) {
      Promise.resolve().then(() => setVisible(true));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting || alreadyVisible()) {
            setVisible(true);
            observer.unobserve(entry.target);
          }
        }
      },
      { threshold, rootMargin: "120px 0px 120px 0px" }
    );

    observer.observe(node);
    return () => observer.disconnect();
  }, [threshold]);

  return [ref, visible] as const;
}
