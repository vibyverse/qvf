// Ordered trajectory identities (spec § 5.5). License: Apache-2.0.
#ifndef QVF_IDENTITY_HPP
#define QVF_IDENTITY_HPP

#include "qvf/json.hpp"
#include <iterator>
#include <optional>
#include <string>

namespace qvf {
namespace detail {

inline constexpr const char* element_symbols[] = {
    "X","H","He","Li","Be","B","C","N","O","F","Ne","Na","Mg","Al","Si","P",
    "S","Cl","Ar","K","Ca","Sc","Ti","V","Cr","Mn","Fe","Co","Ni","Cu","Zn",
    "Ga","Ge","As","Se","Br","Kr","Rb","Sr","Y","Zr","Nb","Mo","Tc","Ru","Rh",
    "Pd","Ag","Cd","In","Sn","Sb","Te","I","Xe","Cs","Ba","La","Ce","Pr","Nd",
    "Pm","Sm","Eu","Gd","Tb","Dy","Ho","Er","Tm","Yb","Lu","Hf","Ta","W","Re",
    "Os","Ir","Pt","Au","Hg","Tl","Pb","Bi","Po","At","Rn","Fr","Ra","Ac","Th",
    "Pa","U","Np","Pu","Am","Cm","Bk","Cf","Es","Fm","Md","No","Lr","Rf","Db",
    "Sg","Bh","Hs","Mt","Ds","Rg","Cn","Nh","Fl","Mc","Lv","Ts","Og"};

inline std::string symbol_for(int z) {
    return z >= 0 && z < static_cast<int>(std::size(element_symbols))
               ? element_symbols[z] : "X";
}

inline std::string identity_error(const Json& meta, std::optional<size_t> count = {}) {
    auto field = [](const Json& obj, const char* name) -> const Json* {
        return obj.is_object() && obj.contains(name) ? &obj.at(name) : nullptr;
    };
    for (const char* key : {"symbols", "atomic_numbers", "atoms"}) {
        const auto* values = field(meta, key);
        if (!values) continue;
        if (!values->is_array()) return {};  // type errors belong to schema validation
        if (!count) count = values->size();
        if (values->size() != *count)
            return std::string("metadata.") + key + " has an inconsistent atom count";
    }
    const auto* symbols = field(meta, "symbols");
    const auto* numbers = field(meta, "atomic_numbers");
    const auto* atoms = field(meta, "atoms");
    if (!count || (!atoms && !(symbols && numbers))) return {};
    for (size_t i = 0; i < *count; ++i) {
        const auto* sym = atoms ? field(atoms->at(i), "symbol") : nullptr;
        const auto* z = atoms ? field(atoms->at(i), "atomic_number") : nullptr;
        const auto* symbol = symbols ? &symbols->at(i) : sym;
        const auto* number = numbers ? &numbers->at(i) : z;
        if (!symbol || !symbol->is_string() || !number || !number->is_number()) continue;
        const auto& name = symbol->as_string();
        const double value = number->as_double();
        auto error = [i] {
            return "metadata atom " + std::to_string(i) + " has conflicting symbols or atomic numbers";
        };
        if ((sym && sym->is_string() && sym->as_string() != name) ||
            (z && z->is_number() && z->as_double() != value)) return error();
        // Only standard elements imply a number. Preserve dummy and custom labels.
        for (size_t n = 1; n < std::size(element_symbols); ++n)
            if (name == element_symbols[n]) {
                if (value != static_cast<double>(n)) return error();
                break;
            }
    }
    return {};
}

}  // namespace detail
}  // namespace qvf
#endif
