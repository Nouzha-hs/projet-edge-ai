/**
 * @file tinyml_model_souss_enriched_v2.h
 * @brief Prévision du déficit J+1 par arbre résiduel, avec décision RAW.
 *        Généré par ai_model/train_enriched_soil_model.py (sans dépendance externe C).
 */
#ifndef TINYML_MODEL_SOUSS_ENRICHED_V2_H_
#define TINYML_MODEL_SOUSS_ENRICHED_V2_H_

#include <stdint.h>

#define SOUSS_ENRICHED_NUM_FEATURES 21

static inline float tinyml_predict_enriched_delta_mm(const float *x) {
    if (x[5] <= 5.68000f) { /* p_eff_mm */
        if (x[18] <= 0.17450f) { /* sm_7_28cm_m3m3 */
            if (x[5] <= 3.00000f) { /* p_eff_mm */
                if (x[3] <= 12.11500f) { /* solar_radiation_mj */
                    if (x[1] <= 74.50000f) { /* humidity_mean_pct */
                        if (x[8] <= 21.19585f) { /* clay_pct */
                            if (x[3] <= 11.61000f) { /* solar_radiation_mj */
                                if (x[0] <= 18.05000f) { /* temp_mean_c */
                                    if (x[17] <= 0.10000f) { /* sm_0_7cm_m3m3 */
                                        return -1.94091f;
                                    } else {
                                        return -0.56824f;
                                    }
                                } else {
                                    if (x[18] <= 0.15050f) { /* sm_7_28cm_m3m3 */
                                        return -0.23471f;
                                    } else {
                                        return 0.40091f;
                                    }
                                }
                            } else {
                                return -3.16615f;
                            }
                        } else {
                            if (x[17] <= 0.07100f) { /* sm_0_7cm_m3m3 */
                                if (x[4] <= 1.91500f) { /* et0_fao_mm */
                                    return -0.53673f;
                                } else {
                                    if (x[18] <= 0.13400f) { /* sm_7_28cm_m3m3 */
                                        if (x[18] <= 0.10650f) { /* sm_7_28cm_m3m3 */
                                            if (x[19] <= 0.11400f) { /* sm_28_100cm_m3m3 */
                                                return -0.02700f;
                                            } else {
                                                return -0.43500f;
                                            }
                                        } else {
                                            return 0.06158f;
                                        }
                                    } else {
                                        return 0.39635f;
                                    }
                                }
                            } else {
                                return 0.76271f;
                            }
                        }
                    } else {
                        if (x[1] <= 76.50000f) { /* humidity_mean_pct */
                            return -3.94200f;
                        } else {
                            if (x[20] <= 0.14814f) { /* sm_root_m3m3 */
                                if (x[17] <= 0.08750f) { /* sm_0_7cm_m3m3 */
                                    if (x[3] <= 10.34500f) { /* solar_radiation_mj */
                                        return -1.75453f;
                                    } else {
                                        if (x[4] <= 2.03500f) { /* et0_fao_mm */
                                            return 0.07708f;
                                        } else {
                                            return -1.09364f;
                                        }
                                    }
                                } else {
                                    if (x[1] <= 79.50000f) { /* humidity_mean_pct */
                                        return -0.08909f;
                                    } else {
                                        if (x[4] <= 1.67000f) { /* et0_fao_mm */
                                            return 0.47580f;
                                        } else {
                                            return 0.86100f;
                                        }
                                    }
                                }
                            } else {
                                return -2.57709f;
                            }
                        }
                    }
                } else {
                    if (x[17] <= 0.11150f) { /* sm_0_7cm_m3m3 */
                        if (x[18] <= 0.15550f) { /* sm_7_28cm_m3m3 */
                            if (x[3] <= 22.27000f) { /* solar_radiation_mj */
                                if (x[3] <= 22.24500f) { /* solar_radiation_mj */
                                    if (x[2] <= 15.55000f) { /* wind_speed_max_ms */
                                        if (x[17] <= 0.09350f) { /* sm_0_7cm_m3m3 */
                                            if (x[18] <= 0.15450f) { /* sm_7_28cm_m3m3 */
                                                if (x[17] <= 0.08850f) { /* sm_0_7cm_m3m3 */
                                                    return 0.09301f;
                                                } else {
                                                    return -0.28329f;
                                                }
                                            } else {
                                                return -0.75940f;
                                            }
                                        } else {
                                            if (x[20] <= 0.14557f) { /* sm_root_m3m3 */
                                                if (x[19] <= 0.14150f) { /* sm_28_100cm_m3m3 */
                                                    return 1.04250f;
                                                } else {
                                                    return 0.49850f;
                                                }
                                            } else {
                                                if (x[3] <= 17.30500f) { /* solar_radiation_mj */
                                                    return -0.93917f;
                                                } else {
                                                    return 0.41307f;
                                                }
                                            }
                                        }
                                    } else {
                                        if (x[2] <= 15.65000f) { /* wind_speed_max_ms */
                                            if (x[3] <= 17.02000f) { /* solar_radiation_mj */
                                                return -4.18309f;
                                            } else {
                                                if (x[20] <= 0.11839f) { /* sm_root_m3m3 */
                                                    return 0.03171f;
                                                } else {
                                                    return 0.18273f;
                                                }
                                            }
                                        } else {
                                            if (x[0] <= 13.55000f) { /* temp_mean_c */
                                                if (x[4] <= 2.77000f) { /* et0_fao_mm */
                                                    return 0.17267f;
                                                } else {
                                                    return -3.19200f;
                                                }
                                            } else {
                                                if (x[2] <= 19.95000f) { /* wind_speed_max_ms */
                                                    return 0.01903f;
                                                } else {
                                                    return -0.19148f;
                                                }
                                            }
                                        }
                                    }
                                } else {
                                    return -1.51323f;
                                }
                            } else {
                                if (x[17] <= 0.09450f) { /* sm_0_7cm_m3m3 */
                                    if (x[19] <= 0.16250f) { /* sm_28_100cm_m3m3 */
                                        if (x[0] <= 21.15000f) { /* temp_mean_c */
                                            if (x[2] <= 16.50000f) { /* wind_speed_max_ms */
                                                if (x[17] <= 0.06650f) { /* sm_0_7cm_m3m3 */
                                                    return 0.24546f;
                                                } else {
                                                    return 0.81071f;
                                                }
                                            } else {
                                                if (x[1] <= 72.50000f) { /* humidity_mean_pct */
                                                    return 0.19449f;
                                                } else {
                                                    return 0.10173f;
                                                }
                                            }
                                        } else {
                                            if (x[2] <= 26.10000f) { /* wind_speed_max_ms */
                                                if (x[7] <= 29.29580f) { /* silt_pct */
                                                    return 0.10822f;
                                                } else {
                                                    return 0.06059f;
                                                }
                                            } else {
                                                if (x[0] <= 26.25000f) { /* temp_mean_c */
                                                    return -0.44236f;
                                                } else {
                                                    return 0.04733f;
                                                }
                                            }
                                        }
                                    } else {
                                        if (x[20] <= 0.17280f) { /* sm_root_m3m3 */
                                            if (x[9] <= 1.57835f) { /* bulk_density_gcm3 */
                                                if (x[20] <= 0.15806f) { /* sm_root_m3m3 */
                                                    return 0.16347f;
                                                } else {
                                                    return 0.27402f;
                                                }
                                            } else {
                                                if (x[20] <= 0.14882f) { /* sm_root_m3m3 */
                                                    return 0.28389f;
                                                } else {
                                                    return 0.70620f;
                                                }
                                            }
                                        } else {
                                            return 0.60353f;
                                        }
                                    }
                                } else {
                                    if (x[3] <= 24.79500f) { /* solar_radiation_mj */
                                        if (x[19] <= 0.15500f) { /* sm_28_100cm_m3m3 */
                                            return -0.22646f;
                                        } else {
                                            return 0.40580f;
                                        }
                                    } else {
                                        if (x[17] <= 0.10450f) { /* sm_0_7cm_m3m3 */
                                            if (x[0] <= 22.45000f) { /* temp_mean_c */
                                                return 0.35688f;
                                            } else {
                                                if (x[3] <= 28.51500f) { /* solar_radiation_mj */
                                                    return 0.87400f;
                                                } else {
                                                    return 0.56200f;
                                                }
                                            }
                                        } else {
                                            return 1.08385f;
                                        }
                                    }
                                }
                            }
                        } else {
                            if (x[9] <= 1.57835f) { /* bulk_density_gcm3 */
                                if (x[3] <= 20.59000f) { /* solar_radiation_mj */
                                    if (x[2] <= 18.30000f) { /* wind_speed_max_ms */
                                        if (x[16] <= 56.13000f) { /* raw_mm */
                                            if (x[17] <= 0.06850f) { /* sm_0_7cm_m3m3 */
                                                if (x[1] <= 69.50000f) { /* humidity_mean_pct */
                                                    return 0.41645f;
                                                } else {
                                                    return 0.27120f;
                                                }
                                            } else {
                                                return 0.55569f;
                                            }
                                        } else {
                                            if (x[17] <= 0.09950f) { /* sm_0_7cm_m3m3 */
                                                if (x[20] <= 0.15140f) { /* sm_root_m3m3 */
                                                    return 0.04324f;
                                                } else {
                                                    return 0.24732f;
                                                }
                                            } else {
                                                return 0.56700f;
                                            }
                                        }
                                    } else {
                                        if (x[1] <= 72.50000f) { /* humidity_mean_pct */
                                            if (x[18] <= 0.16450f) { /* sm_7_28cm_m3m3 */
                                                return -0.23976f;
                                            } else {
                                                return 0.31986f;
                                            }
                                        } else {
                                            return -1.51160f;
                                        }
                                    }
                                } else {
                                    if (x[20] <= 0.18820f) { /* sm_root_m3m3 */
                                        if (x[18] <= 0.16650f) { /* sm_7_28cm_m3m3 */
                                            if (x[2] <= 19.65000f) { /* wind_speed_max_ms */
                                                if (x[3] <= 25.25000f) { /* solar_radiation_mj */
                                                    return 0.36067f;
                                                } else {
                                                    return 0.51167f;
                                                }
                                            } else {
                                                if (x[4] <= 5.95500f) { /* et0_fao_mm */
                                                    return 0.16533f;
                                                } else {
                                                    return 0.43832f;
                                                }
                                            }
                                        } else {
                                            if (x[17] <= 0.08550f) { /* sm_0_7cm_m3m3 */
                                                if (x[17] <= 0.08450f) { /* sm_0_7cm_m3m3 */
                                                    return 0.56170f;
                                                } else {
                                                    return 0.38545f;
                                                }
                                            } else {
                                                return 0.73000f;
                                            }
                                        }
                                    } else {
                                        if (x[18] <= 0.16550f) { /* sm_7_28cm_m3m3 */
                                            return 0.63182f;
                                        } else {
                                            return 0.89176f;
                                        }
                                    }
                                }
                            } else {
                                if (x[17] <= 0.05850f) { /* sm_0_7cm_m3m3 */
                                    if (x[4] <= 3.45500f) { /* et0_fao_mm */
                                        return 0.10980f;
                                    } else {
                                        return 0.74788f;
                                    }
                                } else {
                                    if (x[4] <= 3.01500f) { /* et0_fao_mm */
                                        if (x[18] <= 0.16850f) { /* sm_7_28cm_m3m3 */
                                            return 0.91168f;
                                        } else {
                                            return 0.55020f;
                                        }
                                    } else {
                                        if (x[17] <= 0.07400f) { /* sm_0_7cm_m3m3 */
                                            return 1.11850f;
                                        } else {
                                            return 1.52950f;
                                        }
                                    }
                                }
                            }
                        }
                    } else {
                        if (x[20] <= 0.14262f) { /* sm_root_m3m3 */
                            if (x[4] <= 3.37500f) { /* et0_fao_mm */
                                if (x[4] <= 2.33500f) { /* et0_fao_mm */
                                    if (x[2] <= 11.40000f) { /* wind_speed_max_ms */
                                        return 0.90508f;
                                    } else {
                                        return 0.65100f;
                                    }
                                } else {
                                    if (x[19] <= 0.10700f) { /* sm_28_100cm_m3m3 */
                                        return 1.65471f;
                                    } else {
                                        if (x[17] <= 0.15450f) { /* sm_0_7cm_m3m3 */
                                            if (x[18] <= 0.11250f) { /* sm_7_28cm_m3m3 */
                                                return 0.81733f;
                                            } else {
                                                return 1.25538f;
                                            }
                                        } else {
                                            return 1.41882f;
                                        }
                                    }
                                }
                            } else {
                                if (x[7] <= 29.29580f) { /* silt_pct */
                                    if (x[18] <= 0.13450f) { /* sm_7_28cm_m3m3 */
                                        return 2.10720f;
                                    } else {
                                        return 2.43960f;
                                    }
                                } else {
                                    return 1.59109f;
                                }
                            }
                        } else {
                            if (x[3] <= 15.69500f) { /* solar_radiation_mj */
                                if (x[0] <= 21.10000f) { /* temp_mean_c */
                                    if (x[17] <= 0.17250f) { /* sm_0_7cm_m3m3 */
                                        if (x[17] <= 0.16050f) { /* sm_0_7cm_m3m3 */
                                            if (x[3] <= 13.33500f) { /* solar_radiation_mj */
                                                return -0.39308f;
                                            } else {
                                                if (x[17] <= 0.12550f) { /* sm_0_7cm_m3m3 */
                                                    return 0.29425f;
                                                } else {
                                                    return 0.75786f;
                                                }
                                            }
                                        } else {
                                            return -0.95200f;
                                        }
                                    } else {
                                        if (x[3] <= 13.28500f) { /* solar_radiation_mj */
                                            return 0.50957f;
                                        } else {
                                            if (x[2] <= 12.95000f) { /* wind_speed_max_ms */
                                                return 1.23187f;
                                            } else {
                                                return 0.98888f;
                                            }
                                        }
                                    }
                                } else {
                                    return -1.97750f;
                                }
                            } else {
                                if (x[17] <= 0.14300f) { /* sm_0_7cm_m3m3 */
                                    if (x[2] <= 19.50000f) { /* wind_speed_max_ms */
                                        if (x[1] <= 68.50000f) { /* humidity_mean_pct */
                                            if (x[4] <= 4.01500f) { /* et0_fao_mm */
                                                return 0.37625f;
                                            } else {
                                                if (x[1] <= 38.50000f) { /* humidity_mean_pct */
                                                    return 1.04643f;
                                                } else {
                                                    return 0.75944f;
                                                }
                                            }
                                        } else {
                                            return 1.46620f;
                                        }
                                    } else {
                                        if (x[3] <= 23.08500f) { /* solar_radiation_mj */
                                            if (x[2] <= 22.05000f) { /* wind_speed_max_ms */
                                                return -0.81880f;
                                            } else {
                                                return -0.01400f;
                                            }
                                        } else {
                                            if (x[3] <= 26.02000f) { /* solar_radiation_mj */
                                                return 0.57273f;
                                            } else {
                                                return 1.15900f;
                                            }
                                        }
                                    }
                                } else {
                                    if (x[3] <= 20.95000f) { /* solar_radiation_mj */
                                        if (x[18] <= 0.14250f) { /* sm_7_28cm_m3m3 */
                                            return 0.39260f;
                                        } else {
                                            if (x[12] <= 28.09500f) { /* field_capacity_pct */
                                                if (x[0] <= 19.55000f) { /* temp_mean_c */
                                                    return 0.78167f;
                                                } else {
                                                    return 1.48909f;
                                                }
                                            } else {
                                                return 1.56700f;
                                            }
                                        }
                                    } else {
                                        if (x[17] <= 0.17100f) { /* sm_0_7cm_m3m3 */
                                            return 1.39646f;
                                        } else {
                                            return 1.87833f;
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            } else {
                if (x[17] <= 0.10100f) { /* sm_0_7cm_m3m3 */
                    return -8.70960f;
                } else {
                    if (x[2] <= 18.25000f) { /* wind_speed_max_ms */
                        if (x[1] <= 81.50000f) { /* humidity_mean_pct */
                            return -3.65263f;
                        } else {
                            return -1.21182f;
                        }
                    } else {
                        if (x[20] <= 0.15136f) { /* sm_root_m3m3 */
                            if (x[0] <= 17.75000f) { /* temp_mean_c */
                                return -1.63800f;
                            } else {
                                return -0.74880f;
                            }
                        } else {
                            return 0.01631f;
                        }
                    }
                }
            }
        } else {
            if (x[5] <= 1.72000f) { /* p_eff_mm */
                if (x[18] <= 0.20550f) { /* sm_7_28cm_m3m3 */
                    if (x[3] <= 11.90000f) { /* solar_radiation_mj */
                        if (x[1] <= 79.50000f) { /* humidity_mean_pct */
                            if (x[17] <= 0.16350f) { /* sm_0_7cm_m3m3 */
                                if (x[4] <= 2.32000f) { /* et0_fao_mm */
                                    return -0.01350f;
                                } else {
                                    return 0.70820f;
                                }
                            } else {
                                return -2.22480f;
                            }
                        } else {
                            return 1.13243f;
                        }
                    } else {
                        if (x[17] <= 0.13800f) { /* sm_0_7cm_m3m3 */
                            if (x[16] <= 41.93000f) { /* raw_mm */
                                if (x[4] <= 2.55000f) { /* et0_fao_mm */
                                    if (x[1] <= 77.50000f) { /* humidity_mean_pct */
                                        return 1.24750f;
                                    } else {
                                        return 1.04340f;
                                    }
                                } else {
                                    if (x[17] <= 0.10500f) { /* sm_0_7cm_m3m3 */
                                        return 1.63015f;
                                    } else {
                                        return 1.89600f;
                                    }
                                }
                            } else {
                                if (x[0] <= 20.15000f) { /* temp_mean_c */
                                    if (x[4] <= 4.44000f) { /* et0_fao_mm */
                                        if (x[1] <= 72.50000f) { /* humidity_mean_pct */
                                            if (x[17] <= 0.10050f) { /* sm_0_7cm_m3m3 */
                                                if (x[3] <= 20.42000f) { /* solar_radiation_mj */
                                                    return 0.56603f;
                                                } else {
                                                    return 0.88427f;
                                                }
                                            } else {
                                                if (x[16] <= 56.13000f) { /* raw_mm */
                                                    return 1.26267f;
                                                } else {
                                                    return 0.75863f;
                                                }
                                            }
                                        } else {
                                            if (x[3] <= 16.43500f) { /* solar_radiation_mj */
                                                if (x[2] <= 14.90000f) { /* wind_speed_max_ms */
                                                    return 0.76253f;
                                                } else {
                                                    return -1.14764f;
                                                }
                                            } else {
                                                if (x[17] <= 0.07300f) { /* sm_0_7cm_m3m3 */
                                                    return 0.45323f;
                                                } else {
                                                    return 0.86492f;
                                                }
                                            }
                                        }
                                    } else {
                                        if (x[2] <= 16.00000f) { /* wind_speed_max_ms */
                                            return -1.74760f;
                                        } else {
                                            if (x[2] <= 21.20000f) { /* wind_speed_max_ms */
                                                return 1.03500f;
                                            } else {
                                                return 0.58983f;
                                            }
                                        }
                                    }
                                } else {
                                    if (x[17] <= 0.10700f) { /* sm_0_7cm_m3m3 */
                                        if (x[20] <= 0.18643f) { /* sm_root_m3m3 */
                                            if (x[18] <= 0.18300f) { /* sm_7_28cm_m3m3 */
                                                return 0.67800f;
                                            } else {
                                                return 1.01232f;
                                            }
                                        } else {
                                            return 1.36140f;
                                        }
                                    } else {
                                        return 1.74691f;
                                    }
                                }
                            }
                        } else {
                            if (x[3] <= 21.00000f) { /* solar_radiation_mj */
                                if (x[1] <= 69.50000f) { /* humidity_mean_pct */
                                    if (x[3] <= 15.28000f) { /* solar_radiation_mj */
                                        if (x[18] <= 0.18550f) { /* sm_7_28cm_m3m3 */
                                            return 0.89769f;
                                        } else {
                                            return 1.38541f;
                                        }
                                    } else {
                                        return 0.40055f;
                                    }
                                } else {
                                    if (x[3] <= 13.07500f) { /* solar_radiation_mj */
                                        return 0.61564f;
                                    } else {
                                        if (x[3] <= 15.97500f) { /* solar_radiation_mj */
                                            if (x[17] <= 0.15050f) { /* sm_0_7cm_m3m3 */
                                                return 1.10040f;
                                            } else {
                                                if (x[1] <= 76.50000f) { /* humidity_mean_pct */
                                                    return 1.57317f;
                                                } else {
                                                    return 1.37217f;
                                                }
                                            }
                                        } else {
                                            if (x[0] <= 16.10000f) { /* temp_mean_c */
                                                return 1.61900f;
                                            } else {
                                                return 2.01545f;
                                            }
                                        }
                                    }
                                }
                            } else {
                                if (x[18] <= 0.18650f) { /* sm_7_28cm_m3m3 */
                                    return 2.41867f;
                                } else {
                                    if (x[20] <= 0.16414f) { /* sm_root_m3m3 */
                                        return 1.54900f;
                                    } else {
                                        return 2.13640f;
                                    }
                                }
                            }
                        }
                    }
                } else {
                    if (x[3] <= 17.97500f) { /* solar_radiation_mj */
                        if (x[13] <= 13.70500f) { /* wilting_point_pct */
                            if (x[4] <= 2.23500f) { /* et0_fao_mm */
                                if (x[17] <= 0.24650f) { /* sm_0_7cm_m3m3 */
                                    return 0.04455f;
                                } else {
                                    return 0.79077f;
                                }
                            } else {
                                if (x[18] <= 0.22550f) { /* sm_7_28cm_m3m3 */
                                    if (x[18] <= 0.22050f) { /* sm_7_28cm_m3m3 */
                                        if (x[18] <= 0.21100f) { /* sm_7_28cm_m3m3 */
                                            return 0.90727f;
                                        } else {
                                            if (x[18] <= 0.21650f) { /* sm_7_28cm_m3m3 */
                                                return 1.44500f;
                                            } else {
                                                return 1.17100f;
                                            }
                                        }
                                    } else {
                                        return 0.42917f;
                                    }
                                } else {
                                    if (x[4] <= 3.67500f) { /* et0_fao_mm */
                                        if (x[4] <= 3.17000f) { /* et0_fao_mm */
                                            if (x[19] <= 0.18500f) { /* sm_28_100cm_m3m3 */
                                                if (x[20] <= 0.20952f) { /* sm_root_m3m3 */
                                                    return 1.40161f;
                                                } else {
                                                    return 1.75733f;
                                                }
                                            } else {
                                                return 0.64700f;
                                            }
                                        } else {
                                            return 0.68917f;
                                        }
                                    } else {
                                        return 1.86111f;
                                    }
                                }
                            }
                        } else {
                            if (x[18] <= 0.23050f) { /* sm_7_28cm_m3m3 */
                                if (x[4] <= 2.35500f) { /* et0_fao_mm */
                                    if (x[0] <= 15.15000f) { /* temp_mean_c */
                                        return 1.16588f;
                                    } else {
                                        return 0.53100f;
                                    }
                                } else {
                                    if (x[17] <= 0.16850f) { /* sm_0_7cm_m3m3 */
                                        if (x[3] <= 15.93500f) { /* solar_radiation_mj */
                                            return 1.05920f;
                                        } else {
                                            return 1.55460f;
                                        }
                                    } else {
                                        return 1.83900f;
                                    }
                                }
                            } else {
                                if (x[17] <= 0.23350f) { /* sm_0_7cm_m3m3 */
                                    if (x[20] <= 0.19117f) { /* sm_root_m3m3 */
                                        return 2.09580f;
                                    } else {
                                        if (x[2] <= 14.75000f) { /* wind_speed_max_ms */
                                            if (x[20] <= 0.22015f) { /* sm_root_m3m3 */
                                                return 1.83436f;
                                            } else {
                                                return 1.49160f;
                                            }
                                        } else {
                                            return 0.79920f;
                                        }
                                    }
                                } else {
                                    if (x[1] <= 79.50000f) { /* humidity_mean_pct */
                                        return 2.55033f;
                                    } else {
                                        if (x[0] <= 16.55000f) { /* temp_mean_c */
                                            return 1.79760f;
                                        } else {
                                            return 2.11762f;
                                        }
                                    }
                                }
                            }
                        }
                    } else {
                        if (x[17] <= 0.20350f) { /* sm_0_7cm_m3m3 */
                            if (x[18] <= 0.21850f) { /* sm_7_28cm_m3m3 */
                                if (x[2] <= 16.65000f) { /* wind_speed_max_ms */
                                    return 1.98247f;
                                } else {
                                    return 1.43257f;
                                }
                            } else {
                                if (x[2] <= 15.45000f) { /* wind_speed_max_ms */
                                    return 2.48667f;
                                } else {
                                    if (x[18] <= 0.23350f) { /* sm_7_28cm_m3m3 */
                                        return 1.92040f;
                                    } else {
                                        return 2.25527f;
                                    }
                                }
                            }
                        } else {
                            if (x[4] <= 4.18500f) { /* et0_fao_mm */
                                if (x[2] <= 11.85000f) { /* wind_speed_max_ms */
                                    return 3.03292f;
                                } else {
                                    if (x[16] <= 56.13000f) { /* raw_mm */
                                        return 2.54345f;
                                    } else {
                                        return 2.10500f;
                                    }
                                }
                            } else {
                                return 3.33800f;
                            }
                        }
                    }
                }
            } else {
                if (x[4] <= 2.21000f) { /* et0_fao_mm */
                    if (x[3] <= 11.29000f) { /* solar_radiation_mj */
                        if (x[5] <= 3.24000f) { /* p_eff_mm */
                            return -0.11137f;
                        } else {
                            if (x[4] <= 1.44500f) { /* et0_fao_mm */
                                return -0.38820f;
                            } else {
                                return -1.36253f;
                            }
                        }
                    } else {
                        return -4.72200f;
                    }
                } else {
                    if (x[18] <= 0.19700f) { /* sm_7_28cm_m3m3 */
                        return -0.45855f;
                    } else {
                        return 1.89547f;
                    }
                }
            }
        }
    } else {
        if (x[5] <= 10.44000f) { /* p_eff_mm */
            if (x[17] <= 0.11100f) { /* sm_0_7cm_m3m3 */
                return -9.33160f;
            } else {
                if (x[5] <= 8.36000f) { /* p_eff_mm */
                    if (x[1] <= 80.50000f) { /* humidity_mean_pct */
                        return -6.58217f;
                    } else {
                        if (x[2] <= 16.20000f) { /* wind_speed_max_ms */
                            return -2.54329f;
                        } else {
                            return -4.04640f;
                        }
                    }
                } else {
                    if (x[1] <= 86.50000f) { /* humidity_mean_pct */
                        return -7.62671f;
                    } else {
                        return -4.11960f;
                    }
                }
            }
        } else {
            if (x[3] <= 5.50500f) { /* solar_radiation_mj */
                return -22.47636f;
            } else {
                if (x[3] <= 14.27500f) { /* solar_radiation_mj */
                    if (x[4] <= 1.54500f) { /* et0_fao_mm */
                        return -8.31600f;
                    } else {
                        if (x[4] <= 1.75500f) { /* et0_fao_mm */
                            return -20.81600f;
                        } else {
                            return -11.88725f;
                        }
                    }
                } else {
                    return -5.30140f;
                }
            }
        }
    }
}

static inline float tinyml_predict_enriched_deficit_mm(const float *x) {
    float current_deficit = (x[12] - x[20] * 100.0f)
        * x[11] * 0.1f;
    if (current_deficit < 0.0f) current_deficit = 0.0f;
    float prediction = current_deficit + tinyml_predict_enriched_delta_mm(x);
    return prediction > 0.0f ? prediction : 0.0f;
}

static inline uint8_t tinyml_predict_enriched_irrigation(const float *x) {
    return tinyml_predict_enriched_deficit_mm(x) >= x[16] ? 1U : 0U;
}

#endif /* TINYML_MODEL_SOUSS_ENRICHED_V2_H_ */
