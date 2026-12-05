import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      radius: ["tag", "panel", "control"],
      shadow: ["float"],
      ease: ["instrument"],
    },
    classGroups: {
      "font-size": [{ text: ["meta", "label", "body", "title", "view", "readout-sm", "readout", "readout-lg"] }],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
