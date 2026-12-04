import { Json } from "./api";

/** A model from /api/models: a Tool of kind "model" plus vendor availability. */
export type ModelInfo = Json & {
  id: number; name: string; description: string; config: Json; enabled: boolean;
  provider: string; provider_name: string; key_env: string | null; available: boolean;
};

export const VENDOR_COLORS: Record<string, string> = {
  anthropic: "#d97757", openai: "#10a37f", google: "#4285f4", meta: "#0866ff",
  xai: "#8a8a8a", mistral: "#fa520f", deepseek: "#4d6bfe", moonshot: "#1783ff", mock: "#7a7f8c",
  ollama: "#e0e0e0", lmstudio: "#6d5dfc", mlx: "#a2aaad", local: "#22c58b",
};
