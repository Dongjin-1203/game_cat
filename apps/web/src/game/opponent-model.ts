// 상대 AI의 가중치 파일을 받아 코어의 모델 에이전트로 만든다. 실행값은 상대 목록 응답의 `model`을 그대로 쓴다.
import { ModelAgent, NUM_ACTIONS, OBS_SIZE, RULES_VERSION, ScoreNetwork } from "@game-cat/volley-core";

import type { Opponent } from "@/lib/api/types";

const networks = new Map<string, Promise<ScoreNetwork>>();

async function fetchNetwork({ url, layers }: Opponent["model"]): Promise<ScoreNetwork> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`model file ${response.status}`);
  return ScoreNetwork.fromBuffer(await response.arrayBuffer(), layers as [number, number][]);
}

export async function loadOpponentAgent({ model }: Pick<Opponent, "model">): Promise<ModelAgent> {
  if (model.rules_version !== RULES_VERSION || model.obs_size !== OBS_SIZE || model.num_actions !== NUM_ACTIONS) {
    throw new Error("model does not match this game core");
  }
  let network = networks.get(model.url);
  if (!network) {
    network = fetchNetwork(model);
    networks.set(model.url, network);
    // 실패는 기억하지 않는다. "다시 시도"가 새로 받게 한다.
    network.catch(() => networks.delete(model.url));
  }
  return new ModelAgent(await network, {
    frameSkip: model.frame_skip,
    temperature: model.temperature,
    reactionDelay: model.reaction_delay,
    random: Math.random,
  });
}
