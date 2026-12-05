import "./index.css";
import { Composition, Still } from "remotion";
import { MyComposition } from "./Composition";
import {
  InstagramAd,
  INSTAGRAM_AD_DURATION,
  INSTAGRAM_AD_FPS,
  INSTAGRAM_AD_WIDTH,
  INSTAGRAM_AD_HEIGHT,
} from "./InstagramAd";
import { GKCard } from "./GKCard";
import { ExamReplay, REPLAY_FPS, REPLAY_WIDTH, REPLAY_HEIGHT } from "./ExamReplay";
import { workspaceScript, clatScript } from "./ExamReplay/scripts";

const defaultGKProps = {
  format: "post",
  date: "9 APRIL 2026",
  category: "NATIONAL AFFAIRS . ELECTIONS",
  headline: "Three states.\nOne polling day.",
  headlineAccent: "What every CLAT aspirant must know.",
  facts: [
    "Kerala held elections in a single phase",
    "Assam voted across 31,490 polling stations in 35 districts",
    "Puducherry (UT) also voted - governed under Articles 239-241",
  ],
  bottomText:
    "Article 324 (Election Commission), Article 170 (State Legislature), UT governance under Part VIII.",
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="MyComp"
        component={MyComposition}
        durationInFrames={60}
        fps={30}
        width={1280}
        height={720}
      />

      <Composition
        id="InstagramAd"
        component={InstagramAd}
        durationInFrames={INSTAGRAM_AD_DURATION}
        fps={INSTAGRAM_AD_FPS}
        width={INSTAGRAM_AD_WIDTH}
        height={INSTAGRAM_AD_HEIGHT}
      />

      {/* GK Card - Post format (1:1 Instagram feed) */}
      <Still
        id="GKCardPost"
        component={GKCard as unknown as React.FC<Record<string, unknown>>}
        width={1080}
        height={1080}
        defaultProps={{ ...defaultGKProps, format: "post" }}
      />

      {/* Landing-page hero replays of real exam sessions (nextjs/app/page.tsx, nextjs/app/clat/page.tsx) */}
      <Composition
        id="ExamReplayWorkspace"
        component={ExamReplay}
        durationInFrames={workspaceScript.durationSec * REPLAY_FPS}
        fps={REPLAY_FPS}
        width={REPLAY_WIDTH}
        height={REPLAY_HEIGHT}
        defaultProps={{ script: workspaceScript }}
      />
      <Composition
        id="ExamReplayClat"
        component={ExamReplay}
        durationInFrames={clatScript.durationSec * REPLAY_FPS}
        fps={REPLAY_FPS}
        width={REPLAY_WIDTH}
        height={REPLAY_HEIGHT}
        defaultProps={{ script: clatScript }}
      />
    </>
  );
};
