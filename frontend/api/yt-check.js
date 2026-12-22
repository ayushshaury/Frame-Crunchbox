// Temporary test: does YouTube accept requests from Vercel's servers?
// Uses fixed videos and takes no input. Remove once the answer is known.
const VIDEOS = ["sgTNYNxMK5c", "TxjjdO4gG_M", "dQw4w9WgXcQ"];
const CLIENT = {
  clientName: "VISIONOS",
  clientVersion: "1.02",
  deviceMake: "Apple",
  deviceModel: "RealityDevice17,1",
  userAgent:
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15",
  osName: "visionOS",
  osVersion: "26.5.23O471",
  hl: "en",
};

const get = (url, options = {}) => fetch(url, { ...options, signal: AbortSignal.timeout(8000) });

async function check(videoId) {
  const result = { videoId };
  try {
    const page = await get(`https://www.youtube.com/watch?v=${videoId}&hl=en`, {
      headers: { "User-Agent": CLIENT.userAgent },
    });
    result.page = page.status;
    const visitorData = (await page.text()).match(/"visitorData":"([^"]+)"/)?.[1];
    const visitor = visitorData ? JSON.parse(`"${visitorData}"`) : undefined;

    const player = await get("https://www.youtube.com/youtubei/v1/player?prettyPrint=false", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "User-Agent": CLIENT.userAgent,
        "X-YouTube-Client-Name": "101",
        "X-YouTube-Client-Version": CLIENT.clientVersion,
        Origin: "https://www.youtube.com",
        ...(visitor && { "X-Goog-Visitor-Id": visitor }),
      },
      body: JSON.stringify({
        videoId,
        context: { client: { ...CLIENT, ...(visitor && { visitorData: visitor }) } },
        contentCheckOk: true,
        racyCheckOk: true,
      }),
    });
    result.player = player.status;
    const data = await player.json();
    result.playability = data.playabilityStatus?.status;
    result.reason = data.playabilityStatus?.reason;

    const formats = data.streamingData?.adaptiveFormats?.filter((f) => f.url) ?? [];
    result.maxHeight = Math.max(0, ...formats.map((f) => f.height ?? 0));
    if (formats.length) {
      const media = await get(formats[0].url, {
        headers: { "User-Agent": CLIENT.userAgent, Range: "bytes=0-10485759" },
      });
      result.media = media.status;
      await media.body?.cancel();
    }
  } catch (error) {
    result.error = error.name;
  }
  return result;
}

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "public, s-maxage=30");
  res.status(200).json({
    region: process.env.VERCEL_REGION ?? "local",
    results: await Promise.all(VIDEOS.map(check)),
  });
}
