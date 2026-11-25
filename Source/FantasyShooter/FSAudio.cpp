#include "FSAudio.h"
#include "Components/SceneComponent.h"
#include "Engine/World.h"
#include "Engine/Engine.h"
#include "GameFramework/PlayerController.h"
#include "Camera/PlayerCameraManager.h"
#include "Misc/FileHelper.h"

namespace
{
	constexpr float FsTwoPi = 6.28318531f;

	/**
	 * 配乐总开关。放在文件级而不是只放组件里：开局解析 `-fsnomusic` 时合成器
	 * 可能还没被创建，若靠组件承载这个状态，`SetMusic` 会先跑在开关之前。
	 */
	bool GFS_MusicOn = true;

	FORCEINLINE float FsNoiseU(uint32& S)
	{
		S ^= S << 13;
		S ^= S >> 17;
		S ^= S << 5;
		return (float)(S & 0x00FFFFFFu) * (2.f / 16777215.f) - 1.f;
	}

	FORCEINLINE float FsNoise(FFSVoice& V)
	{
		return FsNoiseU(V.Seed);
	}

	FORCEINLINE float FsSine(float& P, float Freq, float Dt)
	{
		P += Freq * Dt;
		P -= FMath::FloorToFloat(P);
		return FMath::Sin(P * FsTwoPi);
	}

	FORCEINLINE float FsSaw(float& P, float Freq, float Dt)
	{
		P += Freq * Dt;
		P -= FMath::FloorToFloat(P);
		return 2.f * P - 1.f;
	}

	FORCEINLINE float FsEnv(float T, float K)
	{
		return FMath::Exp(-T * K);
	}

	FORCEINLINE float FsAtk(float T, float K)
	{
		return FMath::Min(1.f, T * K);
	}

	/** 单个发声单元的采样值（同时推进相位与时间） */
	float VoiceSample(FFSVoice& V, float Dt)
	{
		const float t = FMath::Max(0.f, V.T);
		float s = 0.f;

		switch (V.Type)
		{
		case EFSSfx::Shot:
		{
			const float F = (160.f + 980.f * FsEnv(t, 34.f)) * V.Pitch;
			const float Tone = FsSine(V.P1, F, Dt);
			const float Sqr = FsSine(V.P2, F * 1.004f, Dt) > 0.f ? 1.f : -1.f;
			const float Noi = FsNoise(V) * FsEnv(t, 55.f) * 0.5f;
			s = (Tone * 0.62f + Sqr * 0.15f + Noi) * FsEnv(t, 23.f);
			break;
		}
		case EFSSfx::ShotHeavy:
		{
			const float Noi = FsNoise(V);
			V.Lp = FMath::Lerp(V.Lp, Noi, 0.18f);
			const float Thump = FsSine(V.P1, (68.f + 62.f * FsEnv(t, 18.f)) * V.Pitch, Dt);
			s = (V.Lp * 0.85f + Thump * 0.72f) * FsEnv(t, 8.5f);
			break;
		}
		case EFSSfx::Laser:
		{
			const float F = (320.f + 1700.f * FsEnv(t, 15.f)) * V.Pitch;
			s = (FsSine(V.P1, F, Dt) * 0.75f + FsSine(V.P2, F * 2.02f, Dt) * 0.20f) * FsEnv(t, 9.5f);
			break;
		}
		case EFSSfx::Bow:
		{
			const float F = 420.f * V.Pitch;
			const float Pluck = FsAtk(t, 220.f) * FsEnv(t, 17.f);
			s = (FsSine(V.P1, F, Dt) * 0.8f + FsSine(V.P2, F * 2.71f, Dt) * 0.24f) * Pluck
				+ FsNoise(V) * FsEnv(t, 90.f) * 0.3f;
			break;
		}
		case EFSSfx::Launcher:
		{
			const float F = (48.f + 52.f * FsEnv(t, 7.f)) * V.Pitch;
			const float Noi = FsNoise(V);
			V.Lp = FMath::Lerp(V.Lp, Noi, 0.10f);
			s = (FsSine(V.P1, F, Dt) * 0.85f + V.Lp * 0.8f) * FsAtk(t, 80.f) * FsEnv(t, 5.2f);
			break;
		}
		case EFSSfx::Hit:
		{
			const float Noi = FsNoise(V);
			V.Lp = FMath::Lerp(V.Lp, Noi, 0.62f);
			s = (Noi - V.Lp) * FsEnv(t, 58.f) * 0.95f
				+ FsSine(V.P1, 1400.f * V.Pitch, Dt) * 0.16f * FsEnv(t, 70.f);
			break;
		}
		case EFSSfx::Kill:
		{
			const float F = (130.f + 190.f * FsEnv(t, 9.f)) * V.Pitch;
			const float Noi = FsNoise(V);
			V.Lp = FMath::Lerp(V.Lp, Noi, 0.25f);
			s = (FsSine(V.P1, F, Dt) * 0.7f + V.Lp * 0.7f) * FsEnv(t, 12.f);
			break;
		}
		case EFSSfx::Hurt:
		{
			const float Vib = 1.f + 0.06f * FMath::Sin(t * 62.f);
			const float F = 148.f * V.Pitch * Vib;
			const float Noi = FsNoise(V);
			V.Lp = FMath::Lerp(V.Lp, Noi, 0.30f);
			s = (FsSaw(V.P1, F, Dt) * 0.42f + FsSaw(V.P2, F * 1.5f, Dt) * 0.20f + V.Lp * 0.35f)
				* FsAtk(t, 120.f) * FsEnv(t, 6.2f);
			break;
		}
		case EFSSfx::Coin:
		{
			const bool bHigh = t > 0.055f;
			const float Local = bHigh ? (t - 0.055f) : t;
			const float F = (bHigh ? 1568.f : 1046.f) * V.Pitch;
			s = (FsSine(V.P1, F, Dt) * 0.8f + FsSine(V.P2, F * 2.f, Dt) * 0.2f)
				* FsAtk(Local, 400.f) * FsEnv(Local, 32.f) * 0.62f;
			break;
		}
		case EFSSfx::Rune:
		{
			const float Step = 0.085f;
			const int32 Idx = FMath::Min(3, (int32)(t / Step));
			const float Local = t - Idx * Step;
			static const float Notes[4] = { 523.25f, 659.25f, 783.99f, 1046.5f };
			const float F = Notes[Idx] * V.Pitch;
			s = (FsSine(V.P1, F, Dt) * 0.7f + FsSine(V.P2, F * 2.f, Dt) * 0.18f)
				* FsAtk(Local, 300.f) * FsEnv(Local, 10.5f) * 0.72f;
			break;
		}
		case EFSSfx::Upgrade:
		{
			const float F = 300.f * FMath::Pow(4.f, FMath::Min(1.f, t / 0.32f)) * V.Pitch;
			s = (FsSine(V.P1, F, Dt) * 0.58f + FsSine(V.P2, F * 1.5f, Dt) * 0.24f)
				* FsAtk(t, 60.f) * FsEnv(t, 6.0f);
			break;
		}
		case EFSSfx::Heal:
		{
			const float F = (t > 0.09f ? 880.f : 660.f) * V.Pitch;
			s = FsSine(V.P1, F, Dt) * FsAtk(t, 90.f) * FsEnv(t, 8.f) * 0.5f;
			break;
		}
		case EFSSfx::WaveStart:
		{
			const float F = 110.f * V.Pitch;
			const float Noi = FsNoise(V);
			V.Lp = FMath::Lerp(V.Lp, Noi, 0.05f);
			s = (FsSine(V.P1, F, Dt) * 0.55f + FsSine(V.P2, F * 1.5f, Dt) * 0.34f
				+ FsSine(V.P3, F * 2.f, Dt) * 0.22f + V.Lp * 0.45f)
				* FsAtk(t, 6.f) * FsEnv(t, 1.5f);
			break;
		}
		case EFSSfx::Boss:
		{
			const float Vib = 1.f + 0.045f * FMath::Sin(t * 31.f);
			const float F = 52.f * V.Pitch * Vib;
			const float Noi = FsNoise(V);
			V.Lp = FMath::Lerp(V.Lp, Noi, 0.08f);
			s = (FsSaw(V.P1, F, Dt) * 0.52f + FsSaw(V.P2, F * 1.99f, Dt) * 0.24f + V.Lp * 0.55f)
				* FsAtk(t, 4.f) * FsEnv(t, 1.1f);
			break;
		}
		case EFSSfx::Dash:
		{
			const float Noi = FsNoise(V);
			const float Cut = 0.05f + 0.5f * FsEnv(t, 12.f);
			V.Lp = FMath::Lerp(V.Lp, Noi, Cut);
			s = V.Lp * FsAtk(t, 90.f) * FsEnv(t, 8.f) * 1.15f;
			break;
		}
		case EFSSfx::Guardian:
		{
			s = (FsSine(V.P1, 880.f * V.Pitch, Dt) * 0.34f
				+ FsSine(V.P2, 1320.f * V.Pitch, Dt) * 0.24f
				+ FsSine(V.P3, 1760.f * V.Pitch, Dt) * 0.17f)
				* FsAtk(t, 40.f) * FsEnv(t, 3.4f);
			break;
		}
		case EFSSfx::GuardianShot:
		{
			const float F = (1500.f - 700.f * FMath::Min(1.f, t / 0.09f)) * V.Pitch;
			s = FsSine(V.P1, F, Dt) * FsEnv(t, 26.f) * 0.45f;
			break;
		}
		case EFSSfx::GameOver:
		{
			const float Step = 0.24f;
			const int32 Idx = FMath::Min(3, (int32)(t / Step));
			const float Local = t - Idx * Step;
			static const float Notes[4] = { 440.f, 349.23f, 261.63f, 196.f };
			const float F = Notes[Idx] * V.Pitch;
			s = (FsSine(V.P1, F, Dt) * 0.7f + FsSine(V.P2, F * 0.5f, Dt) * 0.28f)
				* FsAtk(Local, 60.f) * FsEnv(Local, 4.2f) * 0.75f;
			break;
		}
		case EFSSfx::Beep:
		{
			s = FsSine(V.P1, 880.f * V.Pitch, Dt) * FsAtk(t, 200.f) * FsEnv(t, 22.f) * 0.35f;
			break;
		}
		case EFSSfx::ArtCast:
		{
			// 三招共用这一个"起手"：低频砸地告诉玩家"按到了"，
			// 上升扫频把动作往前推，金属尾给一点仪式感。性格差异只靠 Pitch 分。
			const float Thump = FsSine(V.P1, 64.f * V.Pitch, Dt) * FsEnv(t, 8.5f) * 0.85f;
			const float SweepF = (180.f + 820.f * FMath::Min(1.f, t / 0.14f)) * V.Pitch;
			const float Sweep = FsSine(V.P2, SweepF, Dt) * FsAtk(t, 45.f) * FsEnv(t, 4.6f) * 0.42f;
			const float Tail = FsSine(V.P3, 1560.f * V.Pitch, Dt) * FsAtk(t, 90.f) * FsEnv(t, 3.0f) * 0.16f;
			// 一点点噪声爆点：纯正弦起手会"太干净"，像 UI 音效而不是打击
			const float Crunch = FsNoise(V) * FsEnv(t, 26.f) * 0.22f;
			s = Thump + Sweep + Tail + Crunch;
			break;
		}
		default:
			break;
		}

		V.T += Dt;
		return s;
	}

	float VoiceDuration(EFSSfx Type)
	{
		switch (Type)
		{
		case EFSSfx::Shot: return 0.14f;
		case EFSSfx::ShotHeavy: return 0.30f;
		case EFSSfx::Laser: return 0.22f;
		case EFSSfx::Bow: return 0.18f;
		case EFSSfx::Launcher: return 0.50f;
		case EFSSfx::Hit: return 0.08f;
		case EFSSfx::Kill: return 0.30f;
		case EFSSfx::Hurt: return 0.34f;
		case EFSSfx::Coin: return 0.18f;
		case EFSSfx::Rune: return 0.55f;
		case EFSSfx::Upgrade: return 0.42f;
		case EFSSfx::Heal: return 0.26f;
		case EFSSfx::WaveStart: return 1.20f;
		case EFSSfx::Boss: return 1.50f;
		case EFSSfx::Dash: return 0.28f;
		case EFSSfx::Guardian: return 1.00f;
		case EFSSfx::GuardianShot: return 0.12f;
		case EFSSfx::GameOver: return 1.10f;
		case EFSSfx::Beep: return 0.10f;
		case EFSSfx::ArtCast: return 0.85f;
		default: return 0.2f;
		}
	}
}

// ------------------------------------------------------------------ 配乐引擎

namespace
{
	/**
	 * 和弦表：两小节换一次，Am - F - C - G（i - VI - III - VII，最经得住循环的
	 * 小调进行）。频率直接写死而不是算半音：一旦算错八度，只有拿音高计才看得
	 * 出来，而写死的话错音在听第一遍时就很刺耳。
	 */
	const float MusPad[4][3] =
	{
		{ 220.00f, 261.63f, 329.63f },  // Am  A3 C4 E4
		{ 174.61f, 220.00f, 261.63f },  // F   F3 A3 C4
		{ 261.63f, 329.63f, 392.00f },  // C   C4 E4 G4
		{ 196.00f, 246.94f, 293.66f }   // G   G3 B3 D4
	};
	const float MusBass[4] = { 55.00f, 87.31f, 65.41f, 98.00f };   // A1 F2 C2 G2

	/** 通关用大三和弦：同一组根音抬三音，听感从"悬着"变成"落下来" */
	const float MusVictory[3] = { 220.00f, 277.18f, 329.63f };     // A C# E

	/**
	 * 配乐总电平。各段的 Gain 只描述"相对关系"，真正推多响在这里统一乘：
	 * 峰值压到 0.3~0.4 这一段 —— 低于 0.2 一开打就被枪声盖住，
	 * 高于 0.45 又变成背景音乐在抢戏（玩家会去关音量）。
	 */
	constexpr float MusBus = 2.1f;

	FFSMusicParams ParamsFor(EFSMusic Mode, float Intensity)
	{
		FFSMusicParams P;
		switch (Mode)
		{
		case EFSMusic::Title:
			// 标题页只有铺底和一点贝斯：玩家还没开始，先把空间留出来
			P.BPM = 62.f;
			P.Gain = 0.085f;
			P.PadGain = 0.60f;
			P.BassGain = 0.16f;
			P.ArpGain = 0.10f;
			P.bArp = true;
			P.ArpGate = 0.60f;
			break;

		case EFSMusic::Combat:
			P.BPM = 74.f + 26.f * Intensity;
			P.Gain = 0.130f + 0.050f * Intensity;
			P.PadGain = 0.40f;
			P.BassGain = 0.34f;
			P.ArpGain = 0.20f;
			P.KickGain = 0.38f;
			P.HatGain = 0.16f;
			P.bPerc = true;
			P.bArp = true;
			P.HatGate = 0.32f;
			P.ArpGate = 0.10f;
			break;

		case EFSMusic::Boss:
			P.BPM = 98.f;
			P.Gain = 0.175f;
			P.PadGain = 0.42f;
			P.BassGain = 0.44f;
			P.ArpGain = 0.22f;
			P.KickGain = 0.46f;
			P.HatGain = 0.20f;
			P.bPerc = true;
			P.bArp = true;
			P.bBoss = true;
			P.HatGate = 0.f;
			P.ArpGate = 0.f;
			break;

		case EFSMusic::Death:
			// 抽掉打击乐和琶音，只剩长音慢慢往下沉
			P.BPM = 50.f;
			P.Gain = 0.100f;
			P.PadGain = 0.62f;
			P.BassGain = 0.26f;
			break;

		case EFSMusic::Victory:
			P.BPM = 68.f;
			P.Gain = 0.150f;
			P.PadGain = 0.64f;
			P.BassGain = 0.24f;
			P.ArpGain = 0.24f;
			P.bArp = true;
			P.bMajor = true;
			P.ArpGate = 0.f;
			break;

		default:
			P.Gain = 0.f;
			break;
		}
		return P;
	}
}

void FFSMusicEngine::Reset()
{
	Intensity = 0.f;
	Gain = 0.f;
	Bpm = 72.f;
	MusT = 0.f;
	Step = 0;
	StepClock = 0.f;
	for (int32 i = 0; i < 6; ++i)
	{
		PadPh[i] = 0.f;
	}
	PadHz[0] = 220.f;
	PadHz[1] = 261.63f;
	PadHz[2] = 329.63f;
	BassPh = 0.f;
	BassPh2 = 0.f;
	ArpPh = 0.f;
	KickPh = 0.f;
	HatPh = 0.f;
	HatLp = 0.f;
	BassEnv = 0.f;
	ArpEnv = 0.f;
	KickEnv = 0.f;
	HatEnv = 0.f;
	ArpHz = 440.f;
	bPanFlip = false;
	Seed = 0x9E3779B9u;
}

void FFSMusicEngine::OnStep(const FFSMusicParams& P)
{
	++Step;
	const int32 S = Step & 15;

	if (P.bPerc)
	{
		if (S == 0 || S == 8)
		{
			KickEnv = 1.f;
			KickPh = 0.f;
		}
		if (S == 4 || S == 12)
		{
			HatEnv = (Intensity >= P.HatGate) ? 1.f : 0.f;
		}
		if (P.bBoss && (S == 6 || S == 14))
		{
			// BOSS 段的反拍加花：骨架不动，密度顶上去
			HatEnv = FMath::Max(HatEnv, 0.55f);
		}
	}

	// 贝斯：正拍 + 弱起；紧张度够高才补第 3 拍，低强度时留白才听得见铺底
	if (S == 0 || S == 10 || (S == 8 && Intensity >= 0.35f))
	{
		BassEnv = 1.f;
	}

	if (P.bArp && (S & 1) == 0 && Intensity >= P.ArpGate)
	{
		// 和弦内音按 0-2-1-2 绕一圈：直线上下像音阶练习，绕回来才像旋律
		static const int32 Seq[4] = { 0, 2, 1, 2 };
		const int32 Tone = Seq[(Step >> 1) & 3];
		const int32 Chord = (Step / 32) & 3;
		ArpHz = (P.bMajor ? MusVictory[Tone] : MusPad[Chord][Tone]) * 2.f;
		ArpEnv = 1.f;
		bPanFlip = !bPanFlip;
	}
}

void FFSMusicEngine::Render(float& OutL, float& OutR, float Dt)
{
	OutL = 0.f;
	OutR = 0.f;

	// 强度先平滑再定参数：换段落的那一帧直接跳速度和音量会"咔"一声
	Intensity = FMath::Lerp(Intensity, FMath::Clamp(TargetIntensity, 0.f, 1.f),
		1.f - FMath::Exp(-Dt * 0.9f));
	const FFSMusicParams P = ParamsFor(Mode, Intensity);

	// 逐样本的淡入步长是 1-exp(-Dt*2) ≈ 4e-5，所以"还没起来"绝不能把 Gain 归零：
	// 那样每一帧都从 3.5e-6 重新开始，永远过不了门限，整段配乐会静成一条直线。
	const float GainTarget = bEnabled ? P.Gain : 0.f;
	Gain = FMath::Lerp(Gain, GainTarget, 1.f - FMath::Exp(-Dt * 2.0f));
	if (GainTarget <= 0.f && Gain < 0.0005f)
	{
		Gain = 0.f;
		return;
	}

	MusT += Dt;
	Bpm = FMath::Lerp(Bpm, P.BPM, 1.f - FMath::Exp(-Dt * 0.7f));

	const float StepDur = 15.f / FMath::Clamp(Bpm, 40.f, 170.f);
	StepClock += Dt;
	for (int32 Guard = 0; Guard < 8 && StepClock >= StepDur; ++Guard)
	{
		StepClock -= StepDur;
		OnStep(P);
	}

	// ---- 和声铺底：左右各一组相位，右声道固定失谐 0.35% 当作合唱
	const int32 Chord = (Step / 32) & 3;
	const float* Tone = P.bMajor ? MusVictory : MusPad[Chord];
	const float Glide = 1.f - FMath::Exp(-Dt * 4.5f);
	static const float W[3] = { 1.00f, 0.72f, 0.52f };
	float PadL = 0.f;
	float PadR = 0.f;
	for (int32 i = 0; i < 3; ++i)
	{
		PadHz[i] = FMath::Lerp(PadHz[i], Tone[i], Glide);
		PadL += FsSine(PadPh[i], PadHz[i], Dt) * W[i];
		PadR += FsSine(PadPh[3 + i], PadHz[i] * 1.0035f, Dt) * W[i];
	}
	const float Trem = 0.84f + 0.16f * FMath::Sin(MusT * 0.47f);
	PadL *= 0.30f * P.PadGain * Trem;
	PadR *= 0.30f * P.PadGain * Trem;

	// ---- 贝斯：中置单声道，低频做宽只会让相位互相抵消
	BassEnv *= FMath::Exp(-Dt * 5.5f);
	const float BassF = P.bMajor ? 110.f : MusBass[Chord];
	const float Bass = (FsSine(BassPh, BassF, Dt) * 0.82f
		+ FsSine(BassPh2, BassF * 2.f, Dt) * 0.16f) * BassEnv * P.BassGain;

	// ---- 琶音：等功率声像左右跳，空间感全靠这一条
	ArpEnv *= FMath::Exp(-Dt * 11.f);
	const float ArpS = FsSine(ArpPh, ArpHz, Dt) * ArpEnv * P.ArpGain;
	const float ArpAng = (bPanFlip ? 0.55f : -0.55f) + 1.f;
	const float ArpL = ArpS * FMath::Cos(ArpAng * 0.25f * PI) * 1.41421356f;
	const float ArpR = ArpS * FMath::Sin(ArpAng * 0.25f * PI) * 1.41421356f;

	// ---- 打击：底鼓扫频、踩镲用高通噪声（减法合成，不需要采样）
	KickEnv *= FMath::Exp(-Dt * 10.f);
	const float Kick = FsSine(KickPh, 46.f + 92.f * KickEnv, Dt) * KickEnv * P.KickGain;

	HatEnv *= FMath::Exp(-Dt * 42.f);
	const float HatN = FsNoiseU(Seed);
	HatLp = FMath::Lerp(HatLp, HatN, 0.55f);
	HatPh = HatN - HatLp;
	const float Hat = HatPh * HatEnv * P.HatGain;

	OutL = (PadL + Bass + ArpL + Kick + Hat) * Gain * MusBus;
	OutR = (PadR + Bass * 0.98f + ArpR + Kick + Hat * 1.12f) * Gain * MusBus;
}

// ------------------------------------------------------------------ 合成器

UFSynthComp::UFSynthComp(const FObjectInitializer& ObjectInitializer)
	: Super(ObjectInitializer)
{
	PrimaryComponentTick.bCanEverTick = false;
	bAllowSpatialization = false;
	bAutoDestroy = false;
	bStopWhenOwnerDestroyed = true;
	NumChannels = 2;
}

bool UFSynthComp::Init(int32& SampleRate)
{
	Sr = (SampleRate > 0) ? SampleRate : 48000;
	NumChannels = 2;
	Voices.Reset();
	Voices.Reserve(64);
	AmbGain = 0.f;
	Music.Reset();
	return true;
}

void UFSynthComp::Push(EFSSfx Type, float Vol, float Pan, float Pitch)
{
	FFSVoice V;
	V.Type = Type;
	V.Vol = FMath::Clamp(Vol, 0.f, 2.f);
	V.Pan = FMath::Clamp(Pan, -1.f, 1.f);
	V.Pitch = FMath::Clamp(Pitch, 0.5f, 2.f);
	V.Dur = VoiceDuration(Type);
	V.Seed = ((uint32)FMath::RandRange(1, 0x7FFFFFFF) * 2654435761u) | 1u;
	Pending.Enqueue(V);
}

void UFSynthComp::SetAmbience(bool bOn, float Tension)
{
	AmbOn = bOn ? 1 : 0;
	TensionPct = FMath::Clamp(FMath::RoundToInt(Tension * 100.f), 0, 100);
}

void UFSynthComp::SetMusic(EFSMusic InMode, float InIntensity)
{
	MusMode = (int32)InMode;
	MusIntPct = FMath::Clamp(FMath::RoundToInt(InIntensity * 100.f), 0, 100);
}

int32 UFSynthComp::OnGenerateAudio(float* OutAudio, int32 NumSamples)
{
	if (!OutAudio || NumSamples <= 0)
	{
		return 0;
	}

	const int32 Ch = FMath::Clamp((int32)NumChannels, 1, 2);
	const int32 Frames = NumSamples / Ch;
	if (Frames <= 0)
	{
		return 0;
	}
	FMemory::Memzero(OutAudio, sizeof(float) * NumSamples);

	FFSVoice In;
	while (Pending.Dequeue(In))
	{
		if (Voices.Num() < 64)
		{
			Voices.Add(In);
		}
	}

	const float Dt = 1.f / (float)Sr;
	const bool bMute = Muted.Load() != 0;
	const float AmbVol = (float)AmbVolPct.Load() / 100.f;
	const float MuteGain = bMute ? 0.f : 1.f;

	// 配乐先同步参数：整段调用只在每个回调做一次，逐样本的开销就只剩加减法
	Music.bEnabled = MusOn.Load() != 0;
	Music.Mode = (EFSMusic)FMath::Clamp(MusMode.Load(), 0, (int32)EFSMusic::Victory);
	Music.TargetIntensity = (float)MusIntPct.Load() / 100.f;
	const float MusVol = (float)MusVolPct.Load() / 100.f;

	// 配乐在响的时候底噪让位：两条低频铺在一起只会糊成一团
	const float AmbDuck = (Music.GetGain() > 0.008f) ? 0.45f : 1.f;
	const float AmbTarget = (bMute || AmbOn.Load() == 0 || AmbVol <= 0.001f)
		? 0.f
		: (0.105f + 0.10f * (float)TensionPct.Load() / 100.f) * AmbVol * AmbDuck;

	for (int32 i = 0; i < Frames; ++i)
	{
		float L = 0.f;
		float R = 0.f;

		for (int32 v = 0; v < Voices.Num(); ++v)
		{
			FFSVoice& V = Voices[v];
			const float S = VoiceSample(V, Dt) * V.Vol;
			const float Ang = (V.Pan + 1.f) * 0.25f * PI;
			L += S * FMath::Cos(Ang) * 1.41421356f;
			R += S * FMath::Sin(Ang) * 1.41421356f;
		}

		// 环境底噪：低频持续音 + 心跳式脉冲
		AmbGain = FMath::Lerp(AmbGain, AmbTarget, 1.f - FMath::Exp(-Dt * 1.8f));
		if (AmbGain > 0.0008f)
		{
			AmbT += Dt;
			constexpr float Root = 55.f;
			const float Drone = FsSine(AmbP1, Root, Dt) * 0.50f
				+ FsSine(AmbP2, Root * 1.4983f, Dt) * 0.20f
				+ FsSine(AmbP3, Root * 2.007f, Dt) * 0.09f;
			const float BeatPh = FMath::Fmod(AmbT, 0.56f);
			const float Pulse = FMath::Exp(-BeatPh * 10.f)
				* FsSine(AmbP4, 52.f + 42.f * FMath::Exp(-BeatPh * 24.f), Dt) * 0.7f;
			const float Trem = 0.72f + 0.28f * FMath::Sin(AmbT * 0.6f);
			AmbLp = FMath::Lerp(AmbLp, Drone * Trem + Pulse, 0.35f);

			const float A = AmbLp * AmbGain;
			L += A;
			R += A * 0.93f;
		}

		// 配乐走同一条总线：先算音乐再写输出，削波由下面这一次 clamp 统一兜住
		float MusL = 0.f;
		float MusR = 0.f;
		Music.Render(MusL, MusR, Dt);
		L += MusL * MusVol;
		R += MusR * MusVol;

		OutAudio[i * Ch] = FMath::Clamp(L * MuteGain, -1.f, 1.f);
		if (Ch > 1)
		{
			OutAudio[i * Ch + 1] = FMath::Clamp(R * MuteGain, -1.f, 1.f);
		}
	}

	// 清理已结束的音
	for (int32 v = Voices.Num() - 1; v >= 0; --v)
	{
		if (Voices[v].T >= Voices[v].Dur)
		{
			Voices.RemoveAtSwap(v, 1, EAllowShrinking::No);
		}
	}

	return NumSamples;
}

// ------------------------------------------------------------------ 承载 Actor

AFSAudioRig::AFSAudioRig(const FObjectInitializer& ObjectInitializer)
	: Super(ObjectInitializer)
{
	PrimaryActorTick.bCanEverTick = false;
	bReplicates = false;
	SetCanBeDamaged(false);

	USceneComponent* Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	Root->SetMobility(EComponentMobility::Movable);
	SetRootComponent(Root);

	Synth = CreateDefaultSubobject<UFSynthComp>(TEXT("Synth"));
	if (Synth)
	{
		Synth->SetupAttachment(Root);
	}
}

// ------------------------------------------------------------------ 对外接口

namespace
{
	TWeakObjectPtr<AFSAudioRig> GFS_RigCache;

	/** 只找不建：解析命令行 / 关配乐时不该顺手在世界里生成一个 Actor */
	AFSAudioRig* FindRig(const UObject* Ctx)
	{
		if (!Ctx || !GEngine)
		{
			return nullptr;
		}
		UWorld* W = GEngine->GetWorldFromContextObject(Ctx, EGetWorldErrorMode::ReturnNull);
		if (!W || W->bIsTearingDown)
		{
			return nullptr;
		}
		if (GFS_RigCache.IsValid() && GFS_RigCache->GetWorld() == W)
		{
			return GFS_RigCache.Get();
		}
		return nullptr;
	}

	AFSAudioRig* GetRig(const UObject* Ctx)
	{
		if (AFSAudioRig* Found = FindRig(Ctx))
		{
			return Found;
		}
		if (!Ctx || !GEngine)
		{
			return nullptr;
		}
		UWorld* W = GEngine->GetWorldFromContextObject(Ctx, EGetWorldErrorMode::ReturnNull);
		if (!W || W->bIsTearingDown)
		{
			return nullptr;
		}

		FActorSpawnParameters Params;
		Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
		AFSAudioRig* Rig = W->SpawnActor<AFSAudioRig>(AFSAudioRig::StaticClass(),
			FVector::ZeroVector, FRotator::ZeroRotator, Params);
		GFS_RigCache = Rig;
		if (Rig && Rig->Synth)
		{
			Rig->Synth->Start();
		}
		return Rig;
	}
}

namespace
{
	/** 主音量（进程级，改完立即对所有后续音效生效） */
	float GFS_MasterVolume = 1.f;
}

void FSAudio::Play(const UObject* WorldContext, EFSSfx Sfx, const FVector& Loc, float Volume, float Pitch)
{
	Volume *= GFS_MasterVolume;
	if (Volume <= 0.001f)
	{
		return;
	}

	AFSAudioRig* Rig = GetRig(WorldContext);
	if (!Rig || !Rig->Synth)
	{
		return;
	}

	float Pan = 0.f;
	float Atten = 1.f;
	if (const UWorld* W = Rig->GetWorld())
	{
		if (const APlayerController* PC = W->GetFirstPlayerController())
		{
			if (const APlayerCameraManager* CM = PC->PlayerCameraManager)
			{
				const FVector CamLoc = CM->GetCameraLocation();
				const FRotator CamRot = CM->GetCameraRotation();
				const FVector Right = FRotationMatrix(CamRot).GetUnitAxis(EAxis::Y);
				const FVector Dir = (Loc - CamLoc).GetSafeNormal();
				Pan = FVector::DotProduct(Dir, Right) * 0.8f;
				Atten = 1.f / (1.f + FVector::Dist(CamLoc, Loc) / 2600.f);
			}
		}
	}

	Rig->Synth->Push(Sfx, Volume * FMath::Clamp(Atten, 0.20f, 1.f), Pan, Pitch);
}

void FSAudio::Play2D(const UObject* WorldContext, EFSSfx Sfx, float Volume, float Pitch)
{
	Volume *= GFS_MasterVolume;
	if (Volume <= 0.001f)
	{
		return;
	}
	AFSAudioRig* Rig = GetRig(WorldContext);
	if (Rig && Rig->Synth)
	{
		Rig->Synth->Push(Sfx, Volume, 0.f, Pitch);
	}
}

void FSAudio::SetAmbience(const UObject* WorldContext, bool bOn, float Tension)
{
	AFSAudioRig* Rig = GetRig(WorldContext);
	if (Rig && Rig->Synth)
	{
		Rig->Synth->SetAmbience(bOn, Tension);
	}
}

void FSAudio::SetMusic(const UObject* WorldContext, EFSMusic Mode, float Intensity)
{
	if (!GFS_MusicOn)
	{
		return;
	}
	AFSAudioRig* Rig = GetRig(WorldContext);
	if (Rig && Rig->Synth)
	{
		Rig->Synth->SetMusic(Mode, Intensity);
	}
}

void FSAudio::SetMusicEnabled(const UObject* WorldContext, bool bOn)
{
	GFS_MusicOn = bOn;
	if (AFSAudioRig* Rig = FindRig(WorldContext))
	{
		if (Rig->Synth)
		{
			Rig->Synth->SetMusicEnabled(bOn);
			if (bOn)
			{
				Rig->Synth->SetMusicVolume(GFS_MasterVolume);
			}
		}
	}
}

bool FSAudio::IsMusicEnabled(const UObject* WorldContext)
{
	return GFS_MusicOn;
}

void FSAudio::ToggleMute(const UObject* WorldContext)
{
	AFSAudioRig* Rig = GetRig(WorldContext);
	if (Rig && Rig->Synth)
	{
		Rig->Synth->SetMuted(!Rig->Synth->GetMuted());
	}
}

bool FSAudio::IsMuted(const UObject* WorldContext)
{
	AFSAudioRig* Rig = GetRig(WorldContext);
	return Rig && Rig->Synth ? Rig->Synth->GetMuted() : false;
}

void FSAudio::SetMasterVolume(const UObject* WorldContext, float InVolume)
{
	GFS_MasterVolume = FMath::Clamp(InVolume, 0.f, 1.f);

	// 立刻让环境底噪也跟着变，否则调音量时只能听到下一次音效
	if (AFSAudioRig* Rig = GetRig(WorldContext))
	{
		if (Rig->Synth)
		{
			Rig->Synth->SetAmbienceVolume(GFS_MasterVolume);
			Rig->Synth->SetMusicVolume(GFS_MasterVolume);
		}
	}
}

float FSAudio::GetMasterVolume(const UObject* WorldContext)
{
	return GFS_MasterVolume;
}

// ------------------------------------------------------------------ 离线渲染（-fsmusicdump）

namespace
{
	void WavU16(TArray<uint8>& Out, uint16 V)
	{
		Out.Add((uint8)(V & 0xFF));
		Out.Add((uint8)((V >> 8) & 0xFF));
	}

	void WavU32(TArray<uint8>& Out, uint32 V)
	{
		Out.Add((uint8)(V & 0xFF));
		Out.Add((uint8)((V >> 8) & 0xFF));
		Out.Add((uint8)((V >> 16) & 0xFF));
		Out.Add((uint8)((V >> 24) & 0xFF));
	}

	void WavTag(TArray<uint8>& Out, const char* Tag)
	{
		for (int32 i = 0; i < 4; ++i)
		{
			Out.Add((uint8)Tag[i]);
		}
	}

	/** 16 位 48k 立体声。Pcm 是交错采样，值域 [-1,1] */
	void WriteWav16(const FString& Path, const TArray<float>& Pcm, int32 Rate)
	{
		TArray<uint8> Bytes;
		Bytes.Reserve(Pcm.Num() * 2 + 64);
		const uint32 DataBytes = (uint32)(Pcm.Num() * 2);
		WavTag(Bytes, "RIFF");
		WavU32(Bytes, 36u + DataBytes);
		WavTag(Bytes, "WAVE");
		WavTag(Bytes, "fmt ");
		WavU32(Bytes, 16u);
		WavU16(Bytes, 1u);              // PCM
		WavU16(Bytes, 2u);              // 声道
		WavU32(Bytes, (uint32)Rate);
		WavU32(Bytes, (uint32)Rate * 4u);
		WavU16(Bytes, 4u);              // 每帧字节
		WavU16(Bytes, 16u);             // 位深
		WavTag(Bytes, "data");
		WavU32(Bytes, DataBytes);
		for (float S : Pcm)
		{
			const int32 V = FMath::Clamp(FMath::RoundToInt(S * 32767.f), -32768, 32767);
			WavU16(Bytes, (uint16)(int16)V);
		}
		FFileHelper::SaveArrayToFile(Bytes, *Path);
	}
}

bool FSAudio::RenderMusicPreview(const FString& OutWavPath, TArray<FString>& OutLog)
{
	struct FSeg
	{
		const TCHAR* Name;
		EFSMusic Mode;
		float Intensity;
		float Secs;
		float MinRms;
	};

	// 每段都要"听得见"（RMS 下限）+ "不破"（峰值上限）。下限按段落性格分档：
	// 死亡段本来就该淡，拿战斗段的门限卡它只会误报。
	static const FSeg Segs[] =
	{
		{ TEXT("title"),       EFSMusic::Title,   0.10f, 8.f, 0.020f },
		{ TEXT("combat_low"),  EFSMusic::Combat,  0.05f, 8.f, 0.024f },
		{ TEXT("combat_mid"),  EFSMusic::Combat,  0.50f, 8.f, 0.032f },
		{ TEXT("combat_high"), EFSMusic::Combat,  1.00f, 8.f, 0.038f },
		{ TEXT("boss"),        EFSMusic::Boss,    1.00f, 8.f, 0.042f },
		{ TEXT("death"),       EFSMusic::Death,   0.50f, 6.f, 0.024f },
		{ TEXT("victory"),     EFSMusic::Victory, 0.50f, 8.f, 0.040f }
	};

	constexpr int32 Rate = 48000;
	const float Dt = 1.f / (float)Rate;

	TArray<float> Pcm;
	int32 TotalFrames = 0;
	for (const FSeg& S : Segs)
	{
		TotalFrames += (int32)(S.Secs * Rate);
	}
	Pcm.Reserve(TotalFrames * 2);

	FFSMusicEngine Eng;
	float SegRms[UE_ARRAY_COUNT(Segs)] = { 0.f };
	float SegPeak[UE_ARRAY_COUNT(Segs)] = { 0.f };
	int32 SegClip[UE_ARRAY_COUNT(Segs)] = { 0 };

	bool bPass = true;
	for (int32 si = 0; si < (int32)UE_ARRAY_COUNT(Segs); ++si)
	{
		const FSeg& S = Segs[si];
		Eng.Reset();
		Eng.Mode = S.Mode;
		Eng.TargetIntensity = S.Intensity;
		Eng.bEnabled = true;

		const int32 Frames = (int32)(S.Secs * Rate);
		// 前 40% 只当预热：Gain 从 0 爬到目标要一秒多，把它算进 RMS 会低估
		const int32 MeasureFrom = Frames * 4 / 10;
		double Sum = 0.0;
		int32 Measured = 0;

		for (int32 f = 0; f < Frames; ++f)
		{
			float L = 0.f;
			float R = 0.f;
			Eng.Render(L, R, Dt);
			Pcm.Add(L);
			Pcm.Add(R);

			const float A = FMath::Abs(L);
			if (A > SegPeak[si]) { SegPeak[si] = A; }
			if (A >= 0.999f) { ++SegClip[si]; }

			if (f >= MeasureFrom)
			{
				Sum += (double)L * (double)L;
				++Measured;
			}
		}
		SegRms[si] = (Measured > 0) ? FMath::Sqrt((float)(Sum / (double)Measured)) : 0.f;
	}

	WriteWav16(OutWavPath, Pcm, Rate);

	for (int32 si = 0; si < (int32)UE_ARRAY_COUNT(Segs); ++si)
	{
		const FSeg& S = Segs[si];
		const bool bOk = (SegRms[si] >= S.MinRms) && (SegPeak[si] <= 0.96f) && (SegClip[si] == 0);
		bPass = bPass && bOk;
		OutLog.Add(FString::Printf(
			TEXT("[FSMUSIC] %-11s mode=%d int=%.2f rms=%.4f peak=%.3f clip=%d %s"),
			S.Name, (int32)S.Mode, S.Intensity, SegRms[si], SegPeak[si], SegClip[si],
			bOk ? TEXT("OK") : TEXT("FAIL")));
	}

	// 强度必须真的推得动音量：否则玩家打到最后十波，音乐和第一波一模一样
	const bool bRamp = SegRms[3] > SegRms[1] * 1.10f;
	bPass = bPass && bRamp;
	OutLog.Add(FString::Printf(TEXT("[FSMUSIC] ramp high/low = %.2fx %s"),
		(SegRms[1] > 0.0001f) ? (SegRms[3] / SegRms[1]) : 0.f,
		bRamp ? TEXT("OK") : TEXT("FAIL")));

	// 标题必须比战斗轻，否则标题页会像已经开打
	const bool bTitleQuiet = SegRms[0] < SegRms[2];
	bPass = bPass && bTitleQuiet;
	OutLog.Add(FString::Printf(TEXT("[FSMUSIC] title<combat %s"),
		bTitleQuiet ? TEXT("OK") : TEXT("FAIL")));

	OutLog.Add(FString::Printf(TEXT("[FSMUSIC] total %.1fs frames=%d wav=%s MUSIC_EXIT=%d"),
		(float)TotalFrames / (float)Rate, TotalFrames, *OutWavPath, bPass ? 0 : 1));
	return bPass;
}

