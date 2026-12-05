/* Compile on a host or include in a firmware test build. */
#include <stdio.h>
#include "../Drivers_Custom/Inc/tinyml_model_souss_int8.h"
#include "../Drivers_Custom/Inc/souss_int8_test_vectors.h"
int main(void) {
    unsigned quantization_errors = 0, prediction_errors = 0;
    for (unsigned i = 0; i < SOUSS_INT8_TEST_COUNT; ++i) {
        int8_t q[SOUSS_INT8_FEATURES];
        tinyml_quantize_souss_features(souss_float_test_x[i], q);
        for (unsigned j = 0; j < SOUSS_INT8_FEATURES; ++j)
            quantization_errors += q[j] != souss_int8_expected_q[i][j];
        prediction_errors += tinyml_predict_souss_int8(q) != souss_int8_test_expected[i];
    }
    printf("C/Python float-to-int8: %u/%u feature mismatches\n",
           quantization_errors, SOUSS_INT8_TEST_COUNT * SOUSS_INT8_FEATURES);
    printf("C/Python int8 prediction: %u/%u mismatches\n",
           prediction_errors, SOUSS_INT8_TEST_COUNT);
    return (quantization_errors || prediction_errors) ? 1 : 0;
}
