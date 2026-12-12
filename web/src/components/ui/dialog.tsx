import { Dialog as Primitive } from 'radix-ui';
import type { ReactNode } from 'react';
import { cn } from '../../lib/utils';

export function Dialog({ title, children, className, onClose }: {
  title: string; children: ReactNode; className: string; onClose: () => void;
}) {
  return <Primitive.Root open onOpenChange={open => { if (!open) onClose(); }}>
    <Primitive.Portal>
      <Primitive.Overlay data-slot="dialog-overlay" className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm" />
      <Primitive.Content data-slot="dialog-content" aria-describedby={undefined}
        className={cn("z-50 rounded-xl border border-border bg-card text-card-foreground shadow-lg", className)}>
        <Primitive.Title className="sr-only">{title}</Primitive.Title>
        {children}
      </Primitive.Content>
    </Primitive.Portal>
  </Primitive.Root>;
}
