#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FSCommon.h"
#include "FSProjectile.generated.h"

class UStaticMeshComponent;

UCLASS()
class AFSProjectile : public AActor
{
	GENERATED_BODY()

public:
	AFSProjectile();

	virtual void Tick(float DeltaSeconds) override;

	void Launch(
		const FVector& Start, const FVector& Dir, float InSpeed, float InDamage, int32 InPierce,
		bool bInEnemyOwned, const FLinearColor& InColor, float InScale, bool bInExplosive,
		float InExpRadius, float InExpDamage, AActor* InShooter, bool bInCrit = false);

	/** 谁打的（主动技充能要判断"是不是玩家自己打出来的"） */
	AActor* GetShooter() const { return Shooter; }
	bool IsEnemyOwned() const { return bEnemyOwned; }
	/** 这颗弹是不是暴击：命中时由伤害飘字读取，决定用金字还是白字 */
	bool IsCrit() const { return bCrit; }

protected:
	void HandleHit(AActor* HitActor, const FVector& Point);
	void Explode(const FVector& Point);

	UPROPERTY()
	UStaticMeshComponent* Visual = nullptr;

	UPROPERTY()
	AActor* Shooter = nullptr;

	FVector Dir = FVector::ForwardVector;
	float Speed = 5000.f;
	float Damage = 10.f;
	int32 Pierce = 0;
	bool bEnemyOwned = false;
	/** 暴击弹：伤害已经乘在 Damage 里，这里只作为"命中时的语气标记"传下去 */
	bool bCrit = false;
	bool bExplosive = false;
	float ExpRadius = 0.f;
	float ExpDamage = 0.f;
	float LifeLeft = 2.2f;
	bool bLaunched = false;

	TSet<TWeakObjectPtr<AActor>> HitActors;
};
