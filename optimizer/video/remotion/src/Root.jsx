import { Composition } from "remotion";
import { Explainer, TOTAL_FRAMES } from "./Explainer";
import fixture from "../../data/results.fixture.json";

export const RemotionRoot = () => (
  <Composition
    id="Explainer"
    component={Explainer}
    durationInFrames={TOTAL_FRAMES}
    fps={30}
    width={1920}
    height={1080}
    defaultProps={fixture}
  />
);
