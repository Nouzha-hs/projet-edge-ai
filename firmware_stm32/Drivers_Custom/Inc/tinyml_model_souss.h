/**
 * @file tinyml_model_souss.h
 * @brief Arbre de décision pour le Souss, généré depuis le CSV météo.
 * @details Métriques de latence et mémoire à relever sur STM32.
 */

#ifndef TINYML_MODEL_SOUSS_H_
#define TINYML_MODEL_SOUSS_H_

#include <stdint.h>

/**
 * @return 1 si irrigation requise, 0 sinon
 */
static inline uint8_t tinyml_predict_souss_irrigation(
    float temp_mean_c, float humidity_mean_pct, float wind_speed_max_ms,
    float solar_radiation_mj, float et0_fao_mm, float p_eff_mm) {
    if (humidity_mean_pct <= 65.5000f) {
        if (p_eff_mm <= 0.8400f) {
            if (et0_fao_mm <= 2.3450f) {
                return 0;
            } else {
                return 1;
            }
        } else {
            if (et0_fao_mm <= 4.3400f) {
                return 0;
            } else {
                return 0;
            }
        }
    } else {
        if (et0_fao_mm <= 4.5950f) {
            if (et0_fao_mm <= 2.3450f) {
                return 0;
            } else {
                if (p_eff_mm <= 0.8400f) {
                    return 1;
                } else {
                    return 0;
                }
            }
        } else {
            return 1;
        }
    }
}

#endif /* TINYML_MODEL_SOUSS_H_ */
