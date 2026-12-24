import { useRef } from 'react';
import gsap from 'gsap';
import { useGSAP } from '@gsap/react';

gsap.registerPlugin(useGSAP);
gsap.defaults({ overwrite: 'auto' });

/**
 * Fluid staggered entrance for page headers, cards, and form blocks.
 * Respects prefers-reduced-motion automatically.
 */
export function useStaggerEntrance(selector: string, deps: unknown[] = []) {
  const containerRef = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add('(prefers-reduced-motion: no-preference)', () => {
        const targets = containerRef.current?.querySelectorAll(selector);
        if (!targets || targets.length === 0) return;
        gsap.fromTo(
          targets,
          { y: 18, scale: 0.988, opacity: 0 },
          {
            y: 0,
            scale: 1,
            opacity: 1,
            duration: 0.52,
            stagger: { amount: 0.22, from: 'start' },
            ease: 'power3.out',
            force3D: true,
            clearProps: 'transform,opacity',
          }
        );
      });
    },
    { scope: containerRef, dependencies: deps }
  );

  return containerRef;
}

/**
 * Liquid spring modal/drawer entrance paired with smooth backdrop fade.
 */
export function useModalEntrance() {
  const modalRef = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add('(prefers-reduced-motion: no-preference)', () => {
        const modal = modalRef.current;
        if (!modal) return;
        const overlay = modal.parentElement;
        if (overlay && overlay.classList.contains('modal-overlay')) {
          gsap.fromTo(
            overlay,
            { opacity: 0 },
            { opacity: 1, duration: 0.26, ease: 'power2.out', clearProps: 'opacity' }
          );
        }
        gsap.fromTo(
          modal,
          { y: 24, scale: 0.955, opacity: 0 },
          {
            y: 0,
            scale: 1,
            opacity: 1,
            duration: 0.42,
            ease: 'back.out(1.25)',
            force3D: true,
            clearProps: 'transform,opacity',
          }
        );
      });
    },
    { scope: modalRef }
  );

  return modalRef;
}

/**
 * Silky exponential slide-up reveal for bulk toolbars, survey charts, and dynamic sections.
 */
export function useSlideReveal(trigger: unknown) {
  const ref = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      if (!trigger || !ref.current) return;
      const mm = gsap.matchMedia();
      mm.add('(prefers-reduced-motion: no-preference)', () => {
        gsap.fromTo(
          ref.current,
          { y: 24, scale: 0.97, opacity: 0 },
          {
            y: 0,
            scale: 1,
            opacity: 1,
            duration: 0.38,
            ease: 'expo.out',
            force3D: true,
            clearProps: 'transform,opacity',
          }
        );
      });
    },
    { scope: ref, dependencies: [Boolean(trigger)] }
  );

  return ref;
}

/**
 * Smooth cross-slide transition for route outlets and multi-tab bodies.
 */
export function useTabPanelTransition(activeKey: unknown) {
  const ref = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      if (!ref.current) return;
      const mm = gsap.matchMedia();
      mm.add('(prefers-reduced-motion: no-preference)', () => {
        gsap.fromTo(
          ref.current,
          { y: 12, opacity: 0 },
          {
            y: 0,
            opacity: 1,
            duration: 0.36,
            ease: 'expo.out',
            force3D: true,
            clearProps: 'transform,opacity',
          }
        );
      });
    },
    { scope: ref, dependencies: [activeKey] }
  );

  return ref;
}

/**
 * Staggered entrance for sidebar brand lockup, nav items, and user footer on mount.
 */
export function useSidebarEntrance(selector = '.sb-anim') {
  const ref = useRef<HTMLElement>(null);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add('(prefers-reduced-motion: no-preference)', () => {
        const targets = ref.current?.querySelectorAll(selector);
        if (!targets || targets.length === 0) return;
        gsap.fromTo(
          targets,
          { x: -14, opacity: 0 },
          {
            x: 0,
            opacity: 1,
            duration: 0.44,
            stagger: 0.04,
            ease: 'power3.out',
            force3D: true,
            clearProps: 'transform,opacity',
          }
        );
      });
    },
    { scope: ref }
  );

  return ref;
}
