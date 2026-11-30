<?php
function decide($a, $b, $items) {
    if ($a && $b) {
        foreach ($items as $item) {
            if ($item) {
                return $item;
            }
        }
    }
    return null;
}
