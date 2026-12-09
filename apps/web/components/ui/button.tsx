import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function buttonClass(variant: "primary" | "secondary" = "primary") {
  return cn("button", variant === "secondary" && "button-secondary");
}

export function Button({ className, variant, ...props }: ComponentProps<"button"> & { variant?: "primary" | "secondary" }) {
  return <button className={cn(buttonClass(variant), className)} {...props} />;
}
