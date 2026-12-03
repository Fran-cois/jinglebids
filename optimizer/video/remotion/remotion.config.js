import fs from "node:fs";
import { Config } from "@remotion/cli/config";

// Use the locally installed Chrome when present, so rendering needs no browser download.
const localChrome = process.env.REMOTION_CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
if (fs.existsSync(localChrome)) {
  Config.setBrowserExecutable(localChrome);
  Config.setChromeMode("chrome-for-testing");
}
