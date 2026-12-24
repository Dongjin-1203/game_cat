// 화면이 부르는 API 목록. 실제 클라이언트(http-client.ts)와 가데이터 클라이언트(mock-client.ts)가 함께 따른다.
import type {
  DeleteConfirmRequest,
  GuestClaimResponse,
  GuestSummary,
  Leaderboard,
  LeaderboardFilter,
  LeaderboardMe,
  LoginResponse,
  MatchResult,
  MatchResultFilter,
  MatchResultRequest,
  MatchStartResponse,
  MyMatchList,
  MyStats,
  OpponentList,
  ReplayView,
  User,
} from "./types";

export interface ApiClient {
  getMe(): Promise<User>;
  /** 구글이 준 ID 토큰으로 로그인한다. */
  loginWithGoogle(idToken: string): Promise<LoginResponse>;
  logout(): Promise<void>;
  setNickname(nickname: string): Promise<User>;
  getGuestSummary(): Promise<GuestSummary>;
  claimGuestMatches(): Promise<GuestClaimResponse>;
  listOpponents(): Promise<OpponentList>;
  startMatch(opponentId: string): Promise<MatchStartResponse>;
  submitMatchResult(matchId: string, body: MatchResultRequest): Promise<MatchResult>;
  getMyStats(): Promise<MyStats>;
  listMyMatches(query: { result: MatchResultFilter; cursor?: string | null }): Promise<MyMatchList>;
  getMyMatchReplay(matchId: string): Promise<ReplayView>;
  getLeaderboard(query: { filter: LeaderboardFilter; cursor?: string | null }): Promise<Leaderboard>;
  getMyLeaderboardCard(): Promise<LeaderboardMe>;
  /** 이 게임의 내 기록을 지운다. 계정은 남는다. */
  deleteMyMatches(body: DeleteConfirmRequest): Promise<void>;
  /** 모든 게임의 기록과 회원 정보, 모든 세션을 지운다. */
  deleteMe(body: DeleteConfirmRequest): Promise<void>;
}
