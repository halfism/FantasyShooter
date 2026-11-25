#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "Components/SynthComponent.h"
#include "FSAudio.generated.h"

/** 音效种类（全部为运行时软件合成，不依赖任何音频资源） */
UENUM()
enum class EFSSfx : uint8
{
	Shot,           // 短枪
	ShotHeavy,      // 霰弹 / 火箭筒
	Laser,          // 激光
	Bow,            // 猎弓
	Launcher,       // 火箭筒
	Hit,            // 命中
	Kill,           // 击杀
	Hurt,           // 玩家受伤
	Coin,           // 金币
	Rune,           // 符石
	Upgrade,        // 拾取武器 / 升级
	Heal,           // 回血
	WaveStart,      // 新波次
	Boss,           // BOSS 登场
	Dash,           // 闪现
	Guardian,       // 守护兽降临
	GuardianShot,   // 守护兽开火
	GameOver,       // 结算
	Beep,           // UI / 天气提示
	ArtCast         // 流派主动技起手：低频砸地 + 上升扫频，三招共用只换音高
};

/**
 * 配乐段落。不是"曲目"，而是同一个和弦循环的五种性格：
 * 标题克制、战斗随波次提速加层、BOSS 高压、死亡抽掉打击乐、通关转大三和弦。
 */
enum class EFSMusic : uint8
{
	Off,
	Title,
	Combat,
	Boss,
	Death,
	Victory
};

/** 一段配乐的参数表。作曲规则集中在这里，渲染循环只负责发声。 */
struct FFSMusicParams
{
	float BPM = 72.f;
	float Gain = 0.f;
	float PadGain = 0.f;
	float BassGain = 0.f;
	float ArpGain = 0.f;
	float KickGain = 0.f;
	float HatGain = 0.f;
	bool bPerc = false;
	bool bArp = false;
	bool bMajor = false;
	/** BOSS 段：骨架不变，靠反拍加花把密度顶上去 */
	bool bBoss = false;
	/** 踩镲 / 琶音的进入门限（紧张度低于它就不发），避免一开场就满编 */
	float HatGate = 0.30f;
	float ArpGate = 0.12f;
};

/**
 * 配乐引擎：16 分音符步进器 + 固定和弦表，只有加法和乘法。
 * 刻意不碰 UObject —— 这样 `-fsmusicdump` 能在没有声卡的情况下离线把它渲染成 wav，
 * 再对每段的 RMS / 峰值 / 削波数做断言。听不出问题的混音才敢往玩家耳朵里放。
 */
struct FFSMusicEngine
{
	void Reset();
	void Render(float& OutL, float& OutR, float Dt);

	/** 当前实际音量（0 = 完全静音）。环境底噪靠它决定要不要让位 */
	float GetGain() const { return Gain; }

	// 外部写入（音频线程每帧同步一次）
	EFSMusic Mode = EFSMusic::Off;
	float TargetIntensity = 0.f;
	bool bEnabled = true;

	// 平滑后的运行状态
	float Intensity = 0.f;
	float Gain = 0.f;
	float Bpm = 72.f;
	float MusT = 0.f;

	// 时钟：Step 是 16 分音符计数，32 步（2 小节）换一次和弦
	int32 Step = 0;
	float StepClock = 0.f;

	// 振荡器相位（高 3 个是左声道，低 3 个是右声道，靠 0.35% 失谐拉开宽度）
	float PadPh[6] = { 0.f, 0.f, 0.f, 0.f, 0.f, 0.f };
	float PadHz[3] = { 220.f, 261.63f, 329.63f };
	float BassPh = 0.f;
	float BassPh2 = 0.f;
	float ArpPh = 0.f;
	float KickPh = 0.f;
	float HatPh = 0.f;
	float HatLp = 0.f;

	// 一次性包络
	float BassEnv = 0.f;
	float ArpEnv = 0.f;
	float KickEnv = 0.f;
	float HatEnv = 0.f;

	float ArpHz = 440.f;
	bool bPanFlip = false;
	uint32 Seed = 0x9E3779B9u;

private:
	void OnStep(const FFSMusicParams& P);
};

/** 一个发声单元（纯 C++ 结构，供音频线程使用） */
struct FFSVoice
{
	EFSSfx Type = EFSSfx::Shot;
	float T = 0.f;
	float Dur = 0.2f;
	float Vol = 1.f;
	float Pan = 0.f;
	float Pitch = 1.f;
	float P1 = 0.f;
	float P2 = 0.f;
	float P3 = 0.f;
	float Lp = 0.f;
	uint32 Seed = 1;
};

/**
 * 软件合成器：把若干一次性音效 + 一层环境底噪混合成立体声输出。
 * 所有波形在音频线程实时计算，工程里不需要任何 wav 资源。
 */
UCLASS()
class UFSynthComp : public USynthComponent
{
	GENERATED_BODY()

public:
	UFSynthComp(const FObjectInitializer& ObjectInitializer);

	/** 游戏线程调用：入队一个音效 */
	void Push(EFSSfx Type, float Vol, float Pan, float Pitch);

	/** 环境底噪开关与紧张度（0~1，越高越吵） */
	void SetAmbience(bool bOn, float Tension);

	/** 总静音 */
	void SetMuted(bool bIn) { Muted = bIn ? 1 : 0; }
	bool GetMuted() const { return Muted.Load() != 0; }

	/** 环境底噪单独的音量（调主音量时立刻生效，不用等下一个音效） */
	void SetAmbienceVolume(float In)
	{
		AmbVolPct = FMath::Clamp(FMath::RoundToInt(In * 100.f), 0, 100);
	}

	/** 配乐：Mode 决定性格，Intensity(0..1) 决定速度与层数 */
	void SetMusic(EFSMusic InMode, float InIntensity);

	/** 配乐总开关（-fsnomusic / 暂停菜单静音都走这里） */
	void SetMusicEnabled(bool bIn) { MusOn = bIn ? 1 : 0; }
	bool IsMusicEnabled() const { return MusOn.Load() != 0; }

	/** 配乐跟随主音量（不乘在 Intensity 上——那个控制的是速度与层数） */
	void SetMusicVolume(float In)
	{
		MusVolPct = FMath::Clamp(FMath::RoundToInt(In * 100.f), 0, 100);
	}

	/** 离线渲染用（-fsmusicdump）：直接拿引擎实例灌帧，不经过音频设备 */
	FFSMusicEngine& GetMusicEngine() { return Music; }

protected:
	virtual bool Init(int32& SampleRate) override;
	virtual int32 OnGenerateAudio(float* OutAudio, int32 NumSamples) override;

private:
	TQueue<FFSVoice, EQueueMode::Spsc> Pending;
	TArray<FFSVoice> Voices;

	TAtomic<int32> AmbOn{ 0 };
	TAtomic<int32> TensionPct{ 0 };
	TAtomic<int32> Muted{ 0 };
	TAtomic<int32> AmbVolPct{ 100 };
	TAtomic<int32> MusMode{ 0 };
	TAtomic<int32> MusIntPct{ 0 };
	TAtomic<int32> MusOn{ 1 };
	TAtomic<int32> MusVolPct{ 100 };

	FFSMusicEngine Music;

	float AmbGain = 0.f;
	float AmbT = 0.f;
	float AmbP1 = 0.f;
	float AmbP2 = 0.f;
	float AmbP3 = 0.f;
	float AmbP4 = 0.f;
	float AmbLp = 0.f;
	int32 Sr = 48000;
};

/** 承载合成器的隐藏 Actor（全局唯一） */
UCLASS()
class AFSAudioRig : public AActor
{
	GENERATED_BODY()

public:
	AFSAudioRig(const FObjectInitializer& ObjectInitializer);

	UPROPERTY()
	UFSynthComp* Synth = nullptr;
};

namespace FSAudio
{
	/** 在世界中播放一次音效（带距离衰减与左右声道定位） */
	void Play(const UObject* WorldContext, EFSSfx Sfx, const FVector& Loc, float Volume = 1.f, float Pitch = 1.f);

	/** 无位置音效（UI / 结算） */
	void Play2D(const UObject* WorldContext, EFSSfx Sfx, float Volume = 1.f, float Pitch = 1.f);

	/** 环境底噪：进战斗开，回标题关 */
	void SetAmbience(const UObject* WorldContext, bool bOn, float Tension = 0.f);

	/** 配乐：段落 + 紧张度（0~1） */
	void SetMusic(const UObject* WorldContext, EFSMusic Mode, float Intensity);

	/** 配乐开关：开局解析一次命令行，之后暂停菜单 / 静音也走这里 */
	void SetMusicEnabled(const UObject* WorldContext, bool bOn);
	bool IsMusicEnabled(const UObject* WorldContext);

	/**
	 * 离线渲染七段配乐到 wav，并对每段做数值断言（RMS / 峰值 / 削波）。
	 * 返回是否全部通过；OutLog 收每段的读数，调用方负责打到日志里。
	 */
	bool RenderMusicPreview(const FString& OutWavPath, TArray<FString>& OutLog);

	void ToggleMute(const UObject* WorldContext);
	bool IsMuted(const UObject* WorldContext);

	/** 主音量 0..1（暂停菜单可调） */
	void SetMasterVolume(const UObject* WorldContext, float InVolume);
	float GetMasterVolume(const UObject* WorldContext);
}
