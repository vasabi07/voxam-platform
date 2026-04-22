// VOXAM Daily GK Card - Design Tokens
// Matches the reference designs: newsprint aesthetic, gold accents, serif headlines

export const colors = {
  bg: "#F5F0E8",
  headerBg: "#0A0A0A",
  gold: "#E8C547",
  goldDark: "#B8860B",
  black: "#0A0A0A",
  white: "#FFFFFF",
  gray: "#9A9A9A",
  grayLight: "#BFBFBF",
  factsBg: "#FFFFFF",
  factsBorder: "#D4D0C8",
} as const;

export const fonts = {
  serif: "Georgia, 'Times New Roman', serif",
  sans: "'Inter', 'Helvetica Neue', Arial, sans-serif",
} as const;

// Scale factor for story (1920px height) vs post (1080px height)
export const getScale = (format: "post" | "story") =>
  format === "story" ? 1920 / 1080 : 1;
