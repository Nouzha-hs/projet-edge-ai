/**
 * @file tinyml_model_souss_enriched.h
 * @brief Arbres TinyML enrichis (météo + sol SoilGrids/OpenLandMap + humidité ERA5-Land).
 *        Généré par ai_model/train_enriched_soil_model.py (sans dépendance externe C).
 */
#ifndef TINYML_MODEL_SOUSS_ENRICHED_H_
#define TINYML_MODEL_SOUSS_ENRICHED_H_

#include <stdint.h>

#define SOUSS_ENRICHED_NUM_FEATURES 21

static inline uint8_t tinyml_predict_enriched_irrigation(const float *x) {
    if (x[17] <= 0.10850f) { /* sm_0_7cm_m3m3 */
        if (x[4] <= 4.15500f) { /* et0_fao_mm */
            if (x[4] <= 2.15500f) { /* et0_fao_mm */
                if (x[3] <= 12.28000f) { /* solar_radiation_mj */
                    if (x[7] <= 29.29580f) { /* silt_pct */
                        return 0U;
                    } else {
                        return 0U;
                    }
                } else {
                    if (x[4] <= 2.06500f) { /* et0_fao_mm */
                        return 1U;
                    } else {
                        return 0U;
                    }
                }
            } else {
                if (x[4] <= 4.08500f) { /* et0_fao_mm */
                    if (x[3] <= 23.04000f) { /* solar_radiation_mj */
                        return 0U;
                    } else {
                        return 1U;
                    }
                } else {
                    if (x[20] <= 0.15686f) { /* sm_root_m3m3 */
                        return 0U;
                    } else {
                        return 0U;
                    }
                }
            }
        } else {
            if (x[17] <= 0.07850f) { /* sm_0_7cm_m3m3 */
                if (x[2] <= 29.70000f) { /* wind_speed_max_ms */
                    if (x[1] <= 22.50000f) { /* humidity_mean_pct */
                        return 1U;
                    } else {
                        return 1U;
                    }
                } else {
                    if (x[15] <= 93.18000f) { /* awc_mm */
                        return 0U;
                    } else {
                        return 0U;
                    }
                }
            } else {
                if (x[2] <= 20.35000f) { /* wind_speed_max_ms */
                    if (x[3] <= 22.45500f) { /* solar_radiation_mj */
                        return 0U;
                    } else {
                        return 1U;
                    }
                } else {
                    if (x[1] <= 32.50000f) { /* humidity_mean_pct */
                        return 1U;
                    } else {
                        return 0U;
                    }
                }
            }
        }
    } else {
        if (x[3] <= 16.32500f) { /* solar_radiation_mj */
            if (x[17] <= 0.11950f) { /* sm_0_7cm_m3m3 */
                if (x[20] <= 0.15037f) { /* sm_root_m3m3 */
                    return 0U;
                } else {
                    if (x[1] <= 47.00000f) { /* humidity_mean_pct */
                        return 0U;
                    } else {
                        return 1U;
                    }
                }
            } else {
                if (x[19] <= 0.27550f) { /* sm_28_100cm_m3m3 */
                    if (x[15] <= 93.18000f) { /* awc_mm */
                        return 0U;
                    } else {
                        return 0U;
                    }
                } else {
                    return 0U;
                }
            }
        } else {
            if (x[17] <= 0.16750f) { /* sm_0_7cm_m3m3 */
                if (x[3] <= 21.36500f) { /* solar_radiation_mj */
                    if (x[17] <= 0.11750f) { /* sm_0_7cm_m3m3 */
                        return 0U;
                    } else {
                        return 1U;
                    }
                } else {
                    if (x[2] <= 24.65000f) { /* wind_speed_max_ms */
                        return 0U;
                    } else {
                        return 0U;
                    }
                }
            } else {
                if (x[4] <= 4.83000f) { /* et0_fao_mm */
                    if (x[8] <= 21.19585f) { /* clay_pct */
                        return 0U;
                    } else {
                        return 0U;
                    }
                } else {
                    return 1U;
                }
            }
        }
    }
}

static inline float tinyml_predict_enriched_deficit_mm(const float *x) {
    if (x[20] <= 0.16821f) { /* sm_root_m3m3 */
        if (x[15] <= 117.08000f) { /* awc_mm */
            if (x[20] <= 0.12193f) { /* sm_root_m3m3 */
                if (x[20] <= 0.09116f) { /* sm_root_m3m3 */
                    if (x[20] <= 0.07995f) { /* sm_root_m3m3 */
                        return 129.39348f;
                    } else {
                        return 121.49322f;
                    }
                } else {
                    if (x[20] <= 0.10917f) { /* sm_root_m3m3 */
                        return 114.85214f;
                    } else {
                        return 107.88722f;
                    }
                }
            } else {
                if (x[20] <= 0.14315f) { /* sm_root_m3m3 */
                    if (x[20] <= 0.13201f) { /* sm_root_m3m3 */
                        return 101.91698f;
                    } else {
                        return 96.17507f;
                    }
                } else {
                    if (x[20] <= 0.15704f) { /* sm_root_m3m3 */
                        return 88.58608f;
                    } else {
                        return 81.23035f;
                    }
                }
            }
        } else {
            if (x[20] <= 0.15238f) { /* sm_root_m3m3 */
                if (x[20] <= 0.14669f) { /* sm_root_m3m3 */
                    if (x[20] <= 0.14346f) { /* sm_root_m3m3 */
                        return 130.78426f;
                    } else {
                        return 127.52748f;
                    }
                } else {
                    if (x[20] <= 0.14941f) { /* sm_root_m3m3 */
                        return 124.53227f;
                    } else {
                        return 121.89003f;
                    }
                }
            } else {
                if (x[20] <= 0.15907f) { /* sm_root_m3m3 */
                    if (x[20] <= 0.15551f) { /* sm_root_m3m3 */
                        return 118.86169f;
                    } else {
                        return 115.53347f;
                    }
                } else {
                    if (x[20] <= 0.16334f) { /* sm_root_m3m3 */
                        return 111.81160f;
                    } else {
                        return 107.68595f;
                    }
                }
            }
        }
    } else {
        if (x[20] <= 0.20002f) { /* sm_root_m3m3 */
            if (x[14] <= 21.27500f) { /* theta_crit_pct */
                if (x[20] <= 0.18030f) { /* sm_root_m3m3 */
                    if (x[20] <= 0.17514f) { /* sm_root_m3m3 */
                        return 101.26573f;
                    } else {
                        return 95.67367f;
                    }
                } else {
                    if (x[20] <= 0.19216f) { /* sm_root_m3m3 */
                        return 86.49525f;
                    } else {
                        return 77.04922f;
                    }
                }
            } else {
                if (x[20] <= 0.18333f) { /* sm_root_m3m3 */
                    if (x[12] <= 29.45500f) { /* field_capacity_pct */
                        return 69.34097f;
                    } else {
                        return 75.15455f;
                    }
                } else {
                    if (x[1] <= 83.50000f) { /* humidity_mean_pct */
                        return 64.56074f;
                    } else {
                        return 57.19640f;
                    }
                }
            }
        } else {
            if (x[20] <= 0.23852f) { /* sm_root_m3m3 */
                if (x[20] <= 0.21842f) { /* sm_root_m3m3 */
                    if (x[14] <= 21.27500f) { /* theta_crit_pct */
                        return 63.34066f;
                    } else {
                        return 54.42853f;
                    }
                } else {
                    if (x[20] <= 0.22610f) { /* sm_root_m3m3 */
                        return 49.25872f;
                    } else {
                        return 42.17804f;
                    }
                }
            } else {
                if (x[19] <= 0.27850f) { /* sm_28_100cm_m3m3 */
                    if (x[20] <= 0.24820f) { /* sm_root_m3m3 */
                        return 31.64978f;
                    } else {
                        return 23.61367f;
                    }
                } else {
                    return 7.37810f;
                }
            }
        }
    }
}

#endif /* TINYML_MODEL_SOUSS_ENRICHED_H_ */
