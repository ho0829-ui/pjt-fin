import type { ComponentPropsWithoutRef, ElementType, ReactNode } from "react";

type PanelProps<T extends ElementType> = {
  as?: T;
  children?: ReactNode;
  className?: string;
} & Omit<ComponentPropsWithoutRef<T>, "as" | "className" | "children">;

/** 실사 배경 위 반투명 어두운 패널 (07-design-guide.md §1 패널) */
export function Panel<T extends ElementType = "div">({
  as,
  className = "",
  children,
  ...rest
}: PanelProps<T>) {
  const Tag: ElementType = as ?? "div";
  return (
    <Tag className={`panel p-5 ${className}`} {...rest}>
      {children}
    </Tag>
  );
}
