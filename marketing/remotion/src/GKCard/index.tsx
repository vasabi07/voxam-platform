import React from "react";
import { AbsoluteFill } from "remotion";
import { colors, fonts } from "./styles";

export interface GKCardProps {
  format: "post" | "story";
  date: string;
  category: string;
  headline: string;
  headlineAccent: string;
  subtitle?: string;
  stats?: { num: string; label: string }[];
  factsLabel?: string;
  facts: string[];
  bottomLabel?: string;
  bottomText: string;
}

export const GKCard: React.FC<GKCardProps> = ({
  format,
  date,
  category,
  headline,
  headlineAccent,
  subtitle,
  stats,
  factsLabel = "KEY FACTS",
  facts,
  bottomLabel = "WHY THIS MATTERS FOR CLAT",
  bottomText,
}) => {
  const isStory = format === "story";
  const width = 1080;
  const height = isStory ? 1920 : 1080;

  // Scale spacing for story format
  const s = (v: number) => (isStory ? v * 1.3 : v);

  return (
    <AbsoluteFill
      style={{
        width,
        height,
        backgroundColor: colors.bg,
        fontFamily: fonts.sans,
        display: "flex",
        flexDirection: "column",
        overflow: "hidden",
      }}
    >
      {/* Header Bar */}
      <div
        style={{
          backgroundColor: colors.headerBg,
          borderBottom: `3px solid ${colors.gold}`,
          padding: `${s(18)}px ${s(40)}px`,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <div style={{ display: "flex", alignItems: "baseline", gap: s(12) }}>
          <span
            style={{
              fontFamily: fonts.sans,
              fontWeight: 900,
              fontSize: s(28),
              color: colors.white,
              letterSpacing: "0.15em",
            }}
          >
            VO<span style={{ color: colors.gold }}>X</span>AM
          </span>
          <span
            style={{
              fontSize: s(14),
              color: colors.grayLight,
              letterSpacing: "0.2em",
              fontWeight: 500,
            }}
          >
            DAILY GK
          </span>
        </div>
        <span
          style={{
            fontSize: s(14),
            color: colors.grayLight,
            letterSpacing: "0.1em",
            fontWeight: 500,
          }}
        >
          {date}
        </span>
      </div>

      {/* Category Ribbon */}
      <div
        style={{
          backgroundColor: colors.gold,
          padding: `${s(10)}px ${s(40)}px`,
        }}
      >
        <span
          style={{
            fontSize: s(15),
            fontWeight: 800,
            color: colors.black,
            letterSpacing: "0.08em",
            textTransform: "uppercase",
          }}
        >
          &#x2022; {category}
        </span>
      </div>

      {/* Content Area */}
      <div
        style={{
          flex: 1,
          padding: `${s(28)}px ${s(44)}px ${s(16)}px`,
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-evenly",
        }}
      >
        {/* Headline */}
        <div style={{ marginBottom: s(4) }}>
          <div
            style={{
              fontFamily: fonts.serif,
              fontWeight: 700,
              fontSize: s(42),
              lineHeight: 1.15,
              color: colors.black,
              whiteSpace: "pre-wrap",
            }}
          >
            {headline}
          </div>
          <div
            style={{
              fontFamily: fonts.serif,
              fontWeight: 700,
              fontSize: s(42),
              lineHeight: 1.15,
              color: colors.goldDark,
              whiteSpace: "pre-wrap",
            }}
          >
            {headlineAccent}
          </div>
        </div>

        {/* Divider */}
        <div
          style={{
            width: "100%",
            height: 2,
            backgroundColor: colors.gold,
            marginBottom: s(12),
          }}
        />

        {/* Stats Grid (optional) */}
        {stats && stats.length > 0 && (
          <div
            style={{
              display: "flex",
              border: `1px solid ${colors.factsBorder}`,
              marginBottom: s(12),
            }}
          >
            {stats.map((stat, i) => (
              <div
                key={i}
                style={{
                  flex: 1,
                  padding: `${s(16)}px ${s(12)}px`,
                  textAlign: "center",
                  borderRight:
                    i < stats.length - 1
                      ? `1px solid ${colors.factsBorder}`
                      : "none",
                }}
              >
                <div
                  style={{
                    fontFamily: fonts.serif,
                    fontWeight: 700,
                    fontSize: s(32),
                    color: colors.black,
                  }}
                >
                  {(() => {
                    const m = stat.num.match(
                      /^([₹$€£]?)\s*([\d.,]+)\s*(.*)$/
                    );
                    if (!m) return stat.num;
                    const [, prefix, digits, suffix] = m;
                    if (!prefix && !suffix) return stat.num;
                    return (
                      <>
                        {prefix && (
                          <span style={{ color: colors.goldDark }}>
                            {prefix}
                          </span>
                        )}
                        {digits}
                        {suffix && (
                          <span style={{ color: colors.goldDark }}>
                            {suffix}
                          </span>
                        )}
                      </>
                    );
                  })()}
                </div>
                <div
                  style={{
                    fontSize: s(11),
                    fontWeight: 700,
                    color: colors.gray,
                    letterSpacing: "0.08em",
                    textTransform: "uppercase",
                    marginTop: s(4),
                  }}
                >
                  {stat.label}
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Subtitle (when no stats) */}
        {!stats && subtitle && (
          <div
            style={{
              fontFamily: fonts.serif,
              fontStyle: "italic",
              fontSize: s(18),
              color: colors.gray,
              lineHeight: 1.5,
              marginBottom: s(12),
            }}
          >
            {subtitle}
          </div>
        )}

        {/* Facts Block */}
        <div
          style={{
            border: `1px solid ${colors.factsBorder}`,
            marginTop: s(8),
            marginBottom: s(12),
          }}
        >
          {/* Facts Header */}
          <div
            style={{
              backgroundColor: colors.headerBg,
              padding: `${s(10)}px ${s(20)}px`,
            }}
          >
            <span
              style={{
                fontSize: s(13),
                fontWeight: 800,
                color: colors.gold,
                letterSpacing: "0.12em",
                textTransform: "uppercase",
              }}
            >
              {factsLabel}
            </span>
          </div>
          {/* Facts Body */}
          <div
            style={{
              backgroundColor: colors.factsBg,
              padding: `${s(8)}px ${s(20)}px`,
            }}
          >
            {facts.map((fact, i) => (
              <div
                key={i}
                style={{
                  display: "flex",
                  alignItems: "flex-start",
                  gap: s(12),
                  padding: `${s(10)}px 0`,
                  borderBottom:
                    i < facts.length - 1
                      ? `1px solid ${colors.factsBorder}`
                      : "none",
                }}
              >
                <span
                  style={{
                    color: colors.gold,
                    fontSize: s(18),
                    lineHeight: 1.5,
                    flexShrink: 0,
                  }}
                >
                  &#x2022;
                </span>
                <span
                  style={{
                    fontSize: s(16),
                    color: colors.black,
                    lineHeight: 1.5,
                  }}
                  dangerouslySetInnerHTML={{
                    __html: fact.replace(
                      /\*\*(.*?)\*\*/g,
                      '<strong>$1</strong>'
                    ),
                  }}
                />
              </div>
            ))}
          </div>
        </div>

        {/* Why CLAT Block */}
        <div
          style={{
            backgroundColor: colors.headerBg,
            borderLeft: `4px solid ${colors.gold}`,
            padding: `${s(16)}px ${s(20)}px`,
          }}
        >
          <div
            style={{
              fontSize: s(12),
              fontWeight: 800,
              color: colors.gold,
              letterSpacing: "0.12em",
              textTransform: "uppercase",
              marginBottom: s(8),
            }}
          >
            {bottomLabel}
          </div>
          <div
            style={{
              fontSize: s(15),
              color: colors.white,
              lineHeight: 1.5,
              opacity: 0.9,
            }}
          >
            {bottomText}
          </div>
        </div>
      </div>

      {/* Footer */}
      <div
        style={{
          backgroundColor: colors.headerBg,
          borderTop: `3px solid ${colors.gold}`,
          padding: `${s(14)}px ${s(40)}px`,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <span style={{ fontSize: s(13), color: colors.grayLight }}>
          Get examined &rarr;{" "}
          <span
            style={{
              color: colors.gold,
              textDecoration: "underline",
              fontWeight: 600,
            }}
          >
            voxam.in/clat
          </span>
        </span>
        <span
          style={{
            fontSize: s(13),
            color: colors.grayLight,
            fontWeight: 600,
          }}
        >
          #CLAT2027
        </span>
      </div>
    </AbsoluteFill>
  );
};
