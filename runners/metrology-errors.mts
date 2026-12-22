import { DCCMetrologyError } from '../libs/DCC.TS/dist/index.js';

// Only documented input failures count as rejections. Resource exhaustion and
// unexpected exceptions must remain visible as runner failures.
export function isMetrologyInputError(error: unknown): error is DCCMetrologyError {
    return error instanceof DCCMetrologyError && (
        error.code === 'ERR_METROLOGY_RANGE' ||
        error.code === 'ERR_METROLOGY_INVALID_INPUT' ||
        error.code === 'ERR_METROLOGY_UNIT_MISMATCH'
    );
}
